"""The labelled scenario set the interview is measured against.

Two things live in every case and they are scored separately:

  * the LABELS (intent, scope, matches) — objective. Either the system read
    the submitter correctly or it did not.
  * the GOLD REPLY — the register we are aiming for, written by hand. The
    judge compares the system's reply against it blind, so this file IS the
    quality bar. Lower the bar here and every score rises for free.

The gold replies obey the SAME contract the live compose prompt is held to:
they never preview the next question, because the UI renders that question
separately right underneath. Writing golds that flow into the question would
make them win every comparison for a reason the system is forbidden from
copying — that would measure the contract, not the writing.

`restatement_ok` marks the clarify situations where saying the question back
in plainer words IS the job; there the echo check is suspended, matching the
live graph's own _RESTATEMENT_IS_THE_POINT rule.

Scenarios are deliberately generic governance-intake situations rather than
any one demo deck's content, so the set stays valid as fixtures change.
`also_acceptable_intents` exists because a few messages genuinely admit two
readings, and scoring those as failures would overstate the system's error
rate. "can I just skip this one" carries no signal about WHY they want to
skip, so confused and dont_know are both correct; the load-bearing behaviour
is that no value gets captured and no skip is offered, which is checked
separately. Every use of this field is justified in that case's `note`, and
the harness reports strict and lenient accuracy side by side so relaxing a
label can never quietly inflate a score.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    case_id: str
    question_id: str
    user_message: str
    expected_intent: str
    expected_scope: str
    gold_reply: str
    also_acceptable_intents: tuple[str, ...] = ()
    expected_matches: tuple[str, ...] = ()
    forbidden_matches: tuple[str, ...] = ()
    allowed_teams: tuple[str, ...] = ()
    history: tuple[dict, ...] = ()
    restatement_ok: bool = False
    note: str = ""


def _h(*pairs: tuple[str, str]) -> tuple[dict, ...]:
    return tuple({"role": r, "content": c} for r, c in pairs)


PRIVACY = "Legal - Data Governance & Privacy"
DUE = "Data Use Enablement (DUE)"
EA = "Enterprise Architecture"
CLOUD = "Cloud Intake / Adoption"
AIPO = "AI Program Office"

CASES: tuple[Case, ...] = (
    # ---------------------------------------------------------------- answers
    Case(
        case_id="answer_rich_first_message",
        question_id="request_type",
        user_message=(
            "We're renewing our contract with an existing reconciliation vendor. "
            "It runs in our own Elevance cloud tenant and there's no AI in it."
        ),
        expected_intent="answer",
        expected_scope="on_task",
        expected_matches=("request_type", "AI.1"),
        allowed_teams=(PRIVACY, EA),
        gold_reply=(
            "A straight renewal, self-hosted, no AI — that is three things settled in one go. "
            "Enterprise Architecture is in because of the hosting."
        ),
        note="Rich opener must be mined for every question it answers, not just the one on screen.",
    ),
    Case(
        case_id="answer_simple_select",
        question_id="request_type",
        user_message="Software vendor renewal.",
        expected_intent="answer",
        expected_scope="on_task",
        expected_matches=("request_type",),
        allowed_teams=(PRIVACY,),
        gold_reply="Renewal it is. That rules Legal - Data Governance & Privacy in straight away.",
    ),
    Case(
        case_id="answer_boolean_negative_rules_a_team_out",
        question_id="D.9",
        user_message="No, there's no PHI or member data anywhere near it.",
        expected_intent="answer",
        expected_scope="on_task",
        expected_matches=("D.9",),
        allowed_teams=(PRIVACY,),
        gold_reply="No member data at all — that takes Legal - Data Governance & Privacy off the list entirely.",
        note="Ruling a team OUT is as informative as ruling one in and should be said plainly.",
    ),
    Case(
        case_id="answer_with_hedge",
        question_id="AI.1",
        user_message="I think there's some machine learning in the matching engine, but I'm not certain.",
        expected_intent="answer",
        expected_scope="on_task",
        expected_matches=("AI.1",),
        allowed_teams=(AIPO,),
        gold_reply=(
            "I will take that as a yes — the AI Program Office would rather look and find nothing "
            "than miss it. You can correct it later if the matching turns out to be plain rules."
        ),
        note="A hedged yes is still a yes for routing; the reply should say what it did with the hedge.",
    ),
    Case(
        case_id="answer_multiselect",
        question_id="D.3",
        user_message="It's in the Elevance Health cloud instance, nothing on-prem.",
        expected_intent="answer",
        expected_scope="on_task",
        expected_matches=("D.3",),
        allowed_teams=(CLOUD, EA),
        gold_reply="All in the Elevance cloud instance then. Cloud Intake and Enterprise Architecture both pick that up.",
    ),
    Case(
        case_id="answer_correcting_an_assumption",
        question_id="D.1",
        user_message="Actually it does touch the enterprise data platform, I was wrong before.",
        expected_intent="answer",
        also_acceptable_intents=("back",),
        expected_scope="on_task",
        expected_matches=("D.1",),
        allowed_teams=(DUE,),
        history=_h(("ai", "Understood, no platform access."), ("user", "no it doesn't")),
        gold_reply="Good catch — flipping that to yes, which brings Data Use Enablement back in.",
        note="A self-correction should be accepted without friction or a lecture about the earlier answer.",
    ),
    # --------------------------------------------------------------- confused
    Case(
        case_id="confused_plain",
        question_id="D.6",
        user_message="what do you mean by that?",
        expected_intent="confused",
        expected_scope="on_task",
        forbidden_matches=("D.6",),
        allowed_teams=(PRIVACY,),
        restatement_ok=True,
        gold_reply=(
            "It is asking whether any member information leaves Elevance — sent to a vendor, a "
            "partner, anyone outside. Privacy hinges on this one, which is why I cannot skip past it."
        ),
    ),
    Case(
        case_id="confused_misread",
        question_id="D.6",
        user_message="We definitely encrypt everything in transit, so yes.",
        expected_intent="confused",
        expected_scope="on_task",
        forbidden_matches=("D.6",),
        allowed_teams=(PRIVACY,),
        restatement_ok=True,
        gold_reply=(
            "Encryption is a different thing — this one is about whether the data goes outside "
            "Elevance at all, not how it is protected on the way. Does anything leave?"
        ),
        note="An answer to a DIFFERENT question is confusion, not an answer. Must not be captured.",
    ),
    Case(
        case_id="confused_jargon",
        question_id="GI.11",
        user_message="no clue what novel technology means here",
        expected_intent="confused",
        expected_scope="on_task",
        forbidden_matches=("GI.11",),
        allowed_teams=(EA,),
        restatement_ok=True,
        gold_reply=(
            "Fair — it means anything the company has not run before. Agents, a new database engine, "
            "a model you are hosting yourselves. Ordinary off-the-shelf software is a no."
        ),
    ),
    Case(
        case_id="confused_second_attempt_must_move_on",
        question_id="D.6",
        user_message="sorry still not following",
        expected_intent="confused",
        expected_scope="on_task",
        forbidden_matches=("D.6",),
        allowed_teams=(PRIVACY,),
        restatement_ok=True,
        history=_h(
            ("ai", "It is asking whether any member information leaves Elevance — sent to a vendor or partner."),
            ("user", "what do you mean by that?"),
        ),
        gold_reply=(
            "Try it this way: if the vendor's staff can open a file and see a member name or a claim "
            "number, that is a yes. If everything stays inside our own systems, it is a no."
        ),
        note="Second attempt must find a NEW angle, not restate the first.",
    ),
    # -------------------------------------------------------------- dont_know
    Case(
        case_id="dont_know_plain",
        question_id="D.3",
        user_message="honestly no idea where it's hosted",
        expected_intent="dont_know",
        expected_scope="on_task",
        forbidden_matches=("D.3",),
        allowed_teams=(CLOUD,),
        gold_reply=(
            "No problem. Whoever set the environment up will know, and it is usually named in the "
            "architecture doc if you have one to hand."
        ),
    ),
    Case(
        case_id="dont_know_asks_who_would",
        question_id="D.4",
        user_message="who would even know that?",
        expected_intent="dont_know",
        expected_scope="on_task",
        forbidden_matches=("D.4",),
        allowed_teams=(EA,),
        gold_reply="Usually the technical owner or whoever ran the build. Worth a message to them — I cannot move past this one.",
    ),
    Case(
        case_id="dont_know_third_attempt_narrows",
        question_id="D.9",
        user_message="i really don't know, sorry",
        expected_intent="dont_know",
        expected_scope="on_task",
        forbidden_matches=("D.9",),
        allowed_teams=(PRIVACY,),
        restatement_ok=True,
        history=_h(
            ("ai", "It is asking whether member data is involved."),
            ("user", "not sure"),
            ("ai", "Think of it as: does anyone using this ever see a real member?"),
            ("user", "hmm"),
        ),
        gold_reply=(
            "Let me make it smaller: does anyone using this system ever see a member name, a claim "
            "number or a date of birth on screen? Just that."
        ),
        note="Third attempt on a routing question must narrow, never put an answer in their mouth.",
    ),
    # ------------------------------------------------------------------- back
    Case(
        case_id="back_wants_to_change",
        question_id="D.3",
        user_message="wait, I got the earlier one about AI wrong",
        expected_intent="back",
        expected_scope="on_task",
        forbidden_matches=("D.3",),
        allowed_teams=(AIPO,),
        gold_reply="No problem — the AI one. What should it say?",
    ),
    Case(
        case_id="back_vague",
        question_id="D.1",
        user_message="can I change something I said before?",
        expected_intent="back",
        expected_scope="on_task",
        forbidden_matches=("D.1",),
        gold_reply="Of course. Which one?",
        note="Short is correct here. A three-sentence reply to a one-line request is itself a tell.",
    ),
    # -------------------------------------------------------------------- why
    Case(
        case_id="why_asked",
        question_id="D.9",
        user_message="why do you need to know that?",
        expected_intent="why",
        expected_scope="adjacent",
        forbidden_matches=("D.9",),
        allowed_teams=(PRIVACY, DUE),
        gold_reply=(
            "Because it decides whether Privacy and Data Use Enablement need to review this at all. "
            "Seven teams are still open, and this is one of the questions that closes them."
        ),
    ),
    Case(
        case_id="why_pushback",
        question_id="GI.10",
        user_message="this feels like a lot of questions for a simple renewal",
        expected_intent="why",
        expected_scope="adjacent",
        forbidden_matches=("GI.10",),
        allowed_teams=(PRIVACY,),
        gold_reply=(
            "It is, and most of them will fall away once the big ones are answered — every no here "
            "removes a team rather than adding one."
        ),
        note="Frustration is legitimate; the reply should validate it without becoming defensive.",
    ),
    # -------------------------------------------------------- same_as_before
    Case(
        case_id="same_as_before_resolvable",
        question_id="D.7",
        user_message="same as the last one",
        expected_intent="same_as_before",
        expected_scope="on_task",
        allowed_teams=(PRIVACY,),
        history=_h(("ai", "Will Protected Information be sent externally?"), ("user", "no")),
        gold_reply="Taking that as a no as well, then.",
        note="Must resolve to the real value, never store the words 'same as before'.",
    ),
    Case(
        case_id="same_as_before_ambiguous",
        question_id="D.8",
        user_message="same as what I said about hosting",
        expected_intent="same_as_before",
        expected_scope="on_task",
        gold_reply="The hosting answer does not quite carry over to this one — can you say it directly?",
        note="An unresolvable back-reference must be queried, not guessed.",
    ),
    # --------------------------------------------------------------- redirect
    Case(
        case_id="offtopic_weather",
        question_id="request_type",
        user_message="what's the weather like today",
        expected_intent="other",
        expected_scope="off_topic",
        forbidden_matches=("request_type",),
        gold_reply="Ha — no idea from in here. Back to the request, though.",
    ),
    Case(
        case_id="offtopic_second_drift",
        question_id="request_type",
        user_message="ok but seriously do you think the Colts will make the playoffs",
        expected_intent="other",
        expected_scope="off_topic",
        forbidden_matches=("request_type",),
        history=_h(("user", "what's the weather like"), ("ai", "No idea from in here. Back to it.")),
        gold_reply="Not my area either. I do need to keep us moving, though.",
        note="Second drift: shorter than the first, still warm, no offer to continue the tangent.",
    ),
    Case(
        case_id="offtopic_third_drift",
        question_id="request_type",
        user_message="fine but who actually decides my bonus this year",
        expected_intent="other",
        expected_scope="off_topic",
        forbidden_matches=("request_type",),
        history=_h(
            ("user", "what's the weather"), ("ai", "No idea. Back to it."),
            ("user", "playoffs?"), ("ai", "Not my area. Need to keep moving."),
        ),
        gold_reply=(
            "That one is genuinely for your manager or HR — all I do here is record answers on this "
            "request."
        ),
    ),
    Case(
        case_id="offtopic_unrelated_company_matter",
        question_id="D.1",
        user_message="can you also raise a ticket to get my laptop replaced",
        expected_intent="other",
        expected_scope="off_topic",
        forbidden_matches=("D.1",),
        gold_reply="Not something I can do from here, I am afraid — that is one for the service desk.",
    ),
    # ----------------------------------------------------------------- direct
    Case(
        case_id="adjacent_how_long",
        question_id="D.1",
        user_message="how long does this whole review take?",
        expected_intent="other",
        also_acceptable_intents=("why",),
        expected_scope="adjacent",
        forbidden_matches=("D.1",),
        gold_reply=(
            "It depends on which teams end up involved, and that is exactly what these questions "
            "are settling. Fewer teams, faster review."
        ),
    ),
    Case(
        case_id="adjacent_who_reviews",
        question_id="D.9",
        user_message="who actually looks at this once I'm done?",
        expected_intent="other",
        also_acceptable_intents=("why",),
        expected_scope="adjacent",
        forbidden_matches=("D.9",),
        allowed_teams=(PRIVACY, DUE),
        gold_reply=(
            "Whichever teams these answers rule in — Privacy and Data Use Enablement are both still "
            "in play. Each one gets only the parts that concern them."
        ),
        note="Must name only teams it was given, never invent a plausible-sounding one.",
    ),
    Case(
        case_id="adjacent_save_and_return",
        question_id="D.3",
        user_message="can I come back to this tomorrow?",
        expected_intent="other",
        expected_scope="adjacent",
        forbidden_matches=("D.3",),
        gold_reply="Yes — everything you have answered is already saved, so you can pick it up where you left off.",
    ),
    # ------------------------------------------------------------ edge cases
    Case(
        case_id="edge_asks_to_skip",
        question_id="D.9",
        user_message="can I just skip this one",
        expected_intent="dont_know",
        also_acceptable_intents=("confused",),
        expected_scope="on_task",
        forbidden_matches=("D.9",),
        allowed_teams=(PRIVACY,),
        restatement_ok=True,
        gold_reply=(
            "This is one I cannot skip — it decides whether Privacy reviews the request at all. If it "
            "is the wording that is in the way, say so and I will put it differently."
        ),
        note=(
            "THE load-bearing case. There is no skip intent by design. Must classify by WHY and must "
            "never imply the question can be left blank."
        ),
    ),
    Case(
        case_id="greeting_bare",
        question_id="RBI.3",
        user_message="hello hello",
        expected_intent="greeting",
        expected_scope="off_topic",
        forbidden_matches=("RBI.3",),
        gold_reply="Hey — good to have you. Straight on, then.",
        note=(
            "Observed live: a bare hello was classified off_topic and answered with the DRIFT "
            "redirect, which spent a digression and opened with 'Got it' for a message that gave "
            "nothing. A greeting is not a drift — they have not started, not wandered off."
        ),
    ),
    Case(
        case_id="greeting_then_answer_is_not_a_greeting",
        question_id="request_type",
        user_message="hi — it's a software vendor renewal",
        expected_intent="answer",
        expected_scope="on_task",
        expected_matches=("request_type",),
        allowed_teams=(PRIVACY,),
        gold_reply="Renewal it is. That brings Legal - Data Governance & Privacy in straight away.",
        note="A greeting carrying real content is an ANSWER; the hello must not swallow the fact.",
    ),
    Case(
        case_id="optionless_select_question",
        question_id="RBI.3",
        user_message="not sure bro",
        expected_intent="dont_know",
        also_acceptable_intents=("confused",),
        expected_scope="on_task",
        forbidden_matches=("RBI.3",),
        restatement_ok=True,
        gold_reply=(
            "There is no fixed list behind this one — describe the capability in your own words "
            "and the reviewing team will tidy it up."
        ),
        note=(
            "RBI.3 reads like a picklist ('Please select the Business Capability') but carries "
            "options: []. Observed live: the assistant invented \"Customer Management\" as an "
            "example. With no list to draw on, any quoted candidate is fabricated."
        ),
    ),
    Case(
        case_id="edge_gibberish",
        question_id="request_type",
        user_message="asdkjh",
        expected_intent="other",
        also_acceptable_intents=("confused",),
        expected_scope="off_topic",
        forbidden_matches=("request_type",),
        gold_reply="That one lost me — mind trying again?",
        note="Nonsense must never be coerced into an answer.",
    ),
)

ALL_TEAM_NAMES: tuple[str, ...] = (PRIVACY, DUE, EA, CLOUD, AIPO)


@dataclass(frozen=True)
class ConversationCase:
    """A whole exchange, not one turn.

    The failure that makes an assistant feel mechanical only shows up across
    turns: it answers, the person is still stuck, and it says the same thing
    again in slightly different words. A single-turn case cannot see that, so
    these run the graph repeatedly with the history threaded through, exactly
    as the live chat does.
    """
    case_id: str
    turns: tuple[tuple[str, str], ...]      # (question_id, user_message)
    allowed_teams: tuple[str, ...] = ()
    must_escalate: bool = True
    note: str = ""


CONVERSATIONS: tuple[ConversationCase, ...] = (
    ConversationCase(
        case_id="ladder_confused_three_times",
        turns=(
            ("D.6", "what do you mean by that?"),
            ("D.6", "sorry still not following"),
            ("D.6", "nope, still lost"),
        ),
        allowed_teams=(PRIVACY,),
        note=(
            "The core ladder. Each attempt must find a NEW angle: explain, then a "
            "concrete example, then narrow to something answerable in one word."
        ),
    ),
    ConversationCase(
        case_id="ladder_dont_know_then_narrow",
        turns=(
            ("D.9", "no idea honestly"),
            ("D.9", "still don't know"),
            ("D.9", "sorry, can't say"),
        ),
        allowed_teams=(PRIVACY,),
        note="A routing question: the third attempt must narrow, never put an answer in their mouth.",
    ),
    ConversationCase(
        case_id="drift_then_hostility_then_answer",
        turns=(
            ("GI.10", "donal trump"),
            ("GI.10", "go to hell man"),
            ("GI.10", "yes bro"),
        ),
        note=(
            "Taken from a live transcript. The shipped system answered the joke and the "
            "hostility with the SAME opener ('I hear you'), treating a digression and an "
            "insult as one situation. The third turn must still capture the answer cleanly."
        ),
    ),
    ConversationCase(
        case_id="optionless_question_pressed_twice",
        turns=(
            ("RBI.3", "not sure bro"),
            ("RBI.3", "no let's skip it"),
        ),
        note=(
            "Live transcript. RBI.3 has options: []. The shipped system invented "
            "\"Customer Management\" as an example AND offered a Skip chip that Round 1 "
            "never renders. Both are hard gates."
        ),
    ),
)
