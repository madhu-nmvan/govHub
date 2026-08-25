"""
The five review states and the SLA clock, per the Reviewer tab and the SLA
proposal.

THE ONE RULE THAT SHAPES EVERYTHING: "every day of a request's life is
attributed to exactly one holder — the submitter, a governance team, or the
Task Force Lead. Nothing is counted twice, and the parts always add up to the
total." So a team's elapsed time is wall-clock MINUS every interval the
request was demonstrably somewhere else, and the only way to leave a team's
clock running is for the request to genuinely be with them.

WAITING IS NOT THE SAME AS BEING SLOW. Sending a clarification IS the pause —
there is no separate hold button to forget. The proposal is blunt about why:
today a team's clock keeps running while they wait on an answer, so teams are
measured on time they do not control, and every SLA carries the disclaimer
"assuming we have everything we need". Here entering `waiting_on_submitter`
stops the clock and pushes the due date out by the length of the wait, so the
date on screen stays achievable.

ONE CLOCK PER TEAM PER REQUEST, ACROSS ROUNDS. A team that spends five days
before rejecting and three after the fix has used eight of its ten — not two
fresh allowances. Remediation time counts against the submitter.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

# Reviewer-facing vocabulary. The submitter sees different words for the same
# stored value (see SUBMITTER_LABEL) — the spec is explicit that both views
# read ONE value with audience-appropriate wording "so they cannot
# contradict".
ReviewState = Literal[
    "not_started",
    "in_progress",
    "waiting_on_submitter",
    "on_hold_tfl",
    "decided",
    # Terminal, like "decided" — a team whose review the Task Force Lead
    # cancelled the whole request out from under, not a decision this team
    # ever made itself. Added alongside the other five, none of which change
    # meaning or transitions: a request-level Cancel action needs some way
    # to represent "this team's review is no longer happening" that the
    # existing five states have no room for.
    "cancelled",
]

REVIEWER_LABEL: dict[str, str] = {
    "not_started": "Not started",
    "in_progress": "In progress",
    "waiting_on_submitter": "Waiting on the submitter",
    "on_hold_tfl": "On hold with the Task Force Lead",
    "decided": "Decided",
    "cancelled": "Request cancelled",
}

SUBMITTER_LABEL: dict[str, str] = {
    "not_started": "Not started",
    "in_progress": "In review",
    # The whole point of the state, from the submitter's side.
    "waiting_on_submitter": "Action needed from you",
    "on_hold_tfl": "On hold with the Task Force Lead",
    "decided": "Decided",
    "cancelled": "Request cancelled",
}

# States in which the team's own clock is running. Informed teams never carry
# a clock at all — see `Clock.applies`.
RUNNING_STATES = frozenset({"not_started", "in_progress"})

# REV-14: a reason is MANDATORY on rejection, from this list, with an optional
# note. Extendable on request — the spec says so explicitly.
REJECTION_REASONS: dict[str, str] = {
    "incomplete": "Incomplete request — required information or documents are missing",
    "inaccurate": "Inaccurate or inconsistent request — answers do not match the documents or each other",
    "policy": "Policy or standard not met",
    "design_change": "Design change required — the approach must change before this team can approve",
    "unmitigated_risk": "Unmitigated risk — a risk this team owns has no acceptable mitigation described",
}

# Overdue / nearly-due thresholds. "Configurable" in the spec; constants here,
# in one place, so making them configuration later is a move not a rewrite.
NEARLY_DUE_FRACTION = 0.8


def now() -> datetime:
    return datetime.now(timezone.utc)


# REV-12: "measured ... in business days". Weekends are not the team's time,
# so a 10-day SLA issued on a Thursday is not due the following Sunday.
# Public holidays are deliberately NOT hard-coded — Elevance's calendar is
# configuration nobody has handed over yet, and inventing one would produce
# due dates that are confidently wrong. Adding it is a set literal here.
HOLIDAYS: frozenset[str] = frozenset()


def _is_business_day(d: datetime) -> bool:
    return d.weekday() < 5 and d.date().isoformat() not in HOLIDAYS


def is_business_day(d: datetime) -> bool:
    """Public alias. Callers outside this module need to answer "is the clock
    accruing right now?" (see service._sla's `accruing`), and reaching through
    the underscore to do it would make a private helper part of the contract
    by accident."""
    return _is_business_day(d)


def business_seconds_between(start: datetime, end: datetime) -> float:
    """Elapsed seconds that fall on business days.

    Walks day by day rather than multiplying an average, because the answer
    has to be right at the boundaries: a clock started Friday afternoon and
    read Monday morning has used hours, not three days.
    """
    if end <= start:
        return 0.0
    total = 0.0
    cursor = start
    while cursor < end:
        day_end = (cursor + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        chunk_end = min(day_end, end)
        if _is_business_day(cursor):
            total += (chunk_end - cursor).total_seconds()
        cursor = chunk_end
    return total


def add_business_hours(start: datetime, hours: float) -> datetime:
    """The inverse: when does an SLA of `hours` business-time expire?

    Needed because a due DATE has to skip weekends too — computing elapsed in
    business time but the deadline in calendar time would give a team a due
    date it could not have met.
    """
    remaining = hours * 3600
    cursor = start
    guard = 0
    while remaining > 0 and guard < 4000:
        guard += 1
        day_end = (cursor + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        if _is_business_day(cursor):
            available = (day_end - cursor).total_seconds()
            if available >= remaining:
                return cursor + timedelta(seconds=remaining)
            remaining -= available
        cursor = day_end
    return cursor


@dataclass
class Clock:
    """One team's clock on one request, across every round.

    THE CLOCK NEVER STOPS. Once a request is dispatched, elapsed time runs
    to the decision no matter what happens in between — a clarification with
    the submitter, a Task Force Lead hold, a live review meeting. The promise
    the submitter is given is a wall-clock promise, so anything that pauses it
    makes the reported number quietly optimistic.

    `paused_seconds` / `paused_calendar_seconds` / `paused_since` are still
    recorded, and still exactly as accurate as before. They are now purely
    ATTRIBUTION -- who was holding the request and for how long, which is what
    "time with submitter", the Task Force Lead's held-days bucket and the
    Current time owner panel are built from. What changed is that they are no
    longer subtracted from elapsed time and no longer push the due date out;
    see elapsed_seconds() and due_at() below.
    """

    sla_hours: int
    started_at: Optional[datetime]
    paused_seconds: float = 0.0
    paused_calendar_seconds: float = 0.0
    paused_since: Optional[datetime] = None
    stopped_at: Optional[datetime] = None
    # Informed teams are notified and can read everything, but carry no clock
    # and never reach `decided` (REV-11).
    applies: bool = True

    def _business_pause_total(self, at: datetime) -> float:
        """Business seconds the request spent away from this team.

        Pure attribution now -- it is what paused_seconds_total() reports so
        "time with submitter" and the Task Force Lead's held-days bucket keep
        working. Nothing subtracts it from elapsed time any more.

        (Its calendar-time counterpart, `_pause_total`, existed only to push
        the due date out. The due date no longer moves, so it was removed
        rather than left behind as an attractive nuisance. `paused_calendar_
        seconds` is still recorded on the row for anything that later wants
        real elapsed-time attribution.)
        """
        stored = self.paused_seconds
        live = (
            business_seconds_between(self.paused_since, at) if self.paused_since else 0.0
        )
        # `paused_seconds` is accumulated in business time by the caller
        # (see service._recorded_action), so it needs no conversion here.
        return stored + max(0.0, live)

    def elapsed_seconds(self, at: Optional[datetime] = None) -> float:
        """Time since the clock started, in BUSINESS time (REV-12).

        Never negative and never counts a weekend -- but it DOES count every
        interval the request spent elsewhere. Pause totals are deliberately
        not subtracted here: the clock does not stop for a clarification or a
        hold, so the time still belongs to the elapsed figure. Who was holding
        it during that time is answered by paused_seconds_total(), not by
        removing it from the total.
        """
        if not self.applies or self.started_at is None:
            return 0.0
        at = at or now()
        end = self.stopped_at or at
        return max(0.0, business_seconds_between(self.started_at, end))

    def paused_seconds_total(self, at: Optional[datetime] = None) -> float:
        """Business seconds the submitter has held, INCLUDING the pause that
        is still open.

        Public because reporting needs the same number `elapsed_seconds` is
        already subtracting. Reading `row.paused_seconds` instead — as the
        API did — showed nothing at all until the pause ended, which is
        exactly backwards: the one moment a "waiting on the submitter" figure
        earns its place on screen is while the waiting is happening.
        """
        if not self.applies or self.started_at is None:
            return 0.0
        return self._business_pause_total(at or now())

    def due_at(self, at: Optional[datetime] = None) -> Optional[datetime]:
        """The date on screen. FIXED at dispatch + the SLA allowance.

        It no longer moves out by the length of a pause. A due date that
        slides every time someone is waited on is a date nobody can plan
        against, and it is the same optimism elapsed_seconds() stopped
        applying: the promise is the promise regardless of who is holding the
        request. Still nudged off a weekend, so a due date never lands on one.
        """
        if not self.applies or self.started_at is None:
            return None
        due = add_business_hours(self.started_at, self.sla_hours)
        while not _is_business_day(due):
            due += timedelta(days=1)
        return due

    def remaining_seconds(self, at: Optional[datetime] = None) -> Optional[float]:
        if not self.applies or self.started_at is None:
            return None
        return self.sla_hours * 3600 - self.elapsed_seconds(at)

    def status(self, at: Optional[datetime] = None) -> str:
        """`ok` / `nearly_due` / `overdue` / `not_applicable`."""
        rem = self.remaining_seconds(at)
        if rem is None:
            return "not_applicable"
        if rem < 0:
            return "overdue"
        if self.elapsed_seconds(at) >= self.sla_hours * 3600 * NEARLY_DUE_FRACTION:
            return "nearly_due"
        return "ok"


def can_transition(current: str, target: str) -> bool:
    """Legal moves. Deliberately narrow — the spec's rule is that state
    changes on a RECORDED ACTION, so anything not driven by one of the four
    (note added, clarification sent, clarification answered, decision
    recorded) has no business happening.

    Viewing never appears here, which is the point: opening a request must not
    move it off `not_started`.
    """
    if current == target:
        return True
    allowed: dict[str, set[str]] = {
        "not_started": {"in_progress", "waiting_on_submitter", "on_hold_tfl", "decided", "cancelled"},
        "in_progress": {"waiting_on_submitter", "on_hold_tfl", "decided", "cancelled"},
        # Answering returns it to the team, not to "not started" — someone
        # there has already handled it once.
        "waiting_on_submitter": {"in_progress", "on_hold_tfl", "cancelled"},
        "on_hold_tfl": {"in_progress", "waiting_on_submitter", "cancelled"},
        # A rejected team looks again when the corrected request returns.
        "decided": {"in_progress"},
        # Terminal — nothing transitions out of a cancelled team review.
        "cancelled": set(),
    }
    return target in allowed.get(current, set())
