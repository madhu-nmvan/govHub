import hashlib
import hmac
import logging
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from govhub.workspace.services.agentic_reporting import (
    AgenticReportingError,
    GeminiGovAIChatAgent,
    explicit_report_request,
    infer_dynamic_report_spec,
    previous_dynamic_report_spec,
    previous_report_request,
    report_gate_open,
    requested_chart_type,
)
from govhub.workspace.services.demo_reporting import DemoReportingService
from govhub.workspace.services.reporting import CLOSED_STATUSES, aging_bucket, apply_visual_preference, build_report_artifact, days_between, days_until, month_label
from govhub.workspace.store.table import ConditionalWriteError
from govhub.workspace.store.workbook_mapping import read_trigger_mapping
from govhub.core.paths import DOCS_DIR


UTC = timezone.utc
LOGGER = logging.getLogger(__name__)
ADMIN_REFERENCE_VERSION = 2


def _session_hours() -> float:
    """How long a sign-in lasts. `GOVHUB_SESSION_HOURS` overrides the default."""
    raw = os.getenv("GOVHUB_SESSION_HOURS", "24")
    try:
        hours = float(raw)
    except ValueError:
        return 24.0
    # A zero or negative TTL would expire every session the instant it was
    # created, locking everyone out of a running system with no error to
    # explain it. Refuse the value rather than honour it.
    return hours if hours > 0 else 24.0


class ApiError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


ROLE_CAPABILITIES = {
    "request-owner": ["resolve-clarification"],
    "expert-reviewer": ["record-expert-decisions"],
    "decision-owner": ["record-final-decision"],
    "taskforce-lead": ["manage-portfolio"],
    # Deliberately NO "manage-portfolio": a Domain Lead reads a Task Force
    # Lead's portfolio and can do nothing to it. Every mutating path in
    # taskforce_service.py gates on require_role(..., "taskforce-lead"), so
    # withholding that role is what actually enforces read-only -- the
    # `readOnly` flag the UI reads is a reflection of this, not the rule.
    "domain-lead": ["view-portfolio"],
    "administrator": ["resolve-clarification", "record-expert-decisions", "record-final-decision", "manage-portfolio", "administer"],
}

ROLE_WORKSPACES = {
    "request-owner": "submitter",
    "expert-reviewer": "reviewer",
    "decision-owner": "reviewer",
    "taskforce-lead": "taskforce",
    # Same workspace, same screens -- TFL-04: "They are a role, not a separate
    # persona: same screens, own directory group, permissions limited."
    "domain-lead": "taskforce",
    "administrator": "admin",
}

DEMO_USERS = [
    # "Submitter", not a person's name -- deliberately generic (unlike
    # Reviewer/Task Force Lead, which use real names), and picked to avoid
    # colliding with any placeholder-name trigger in
    # frontend/src/lib/demoIdentity.ts (e.g. "Demo Sub"/"Demo Submitter"
    # silently displays as "Rachel Morgan" there).
    ("submitter", "Submitter", "request-owner"),
    ("demorev", "Demo Rev", "expert-reviewer"),
    ("demodec", "Demo Dec", "decision-owner"),
    ("carol", "Carol Haupt", "taskforce-lead"),
    # `jennifer`/`lysa` are the other two of the three real Task Force Leads
    # app/taskforce/service.py's assignment engine assigns to
    # (USER-TFL-002/USER-TFL-003 -- see DEMO_USER_IDS below) -- not optional
    # extras, load-bearing for 2 of its 3 assignment rule branches. They used
    # to exist only via a one-time seed_postgres.py import, so a full store
    # reset (SERVICE.seed(force=True)) silently dropped them while every
    # other account here got re-created by this same idempotent upsert.
    # Listing them here closes that gap.
    ("jennifer", "Jennifer Hartman", "taskforce-lead"),
    ("lysa", "Lysa Rowe", "taskforce-lead"),
    ("demoadmin", "Demo Admin", "administrator"),
]


def login_username(raw: str) -> str:
    """Mirrors schemas.py's LoginInput.normalize_username() exactly (strip +
    lower). The login endpoint normalizes whatever username it receives
    before it ever reaches this module, so any stored username or lookup key
    that skipped this step would silently 404/401 the moment it contains a
    real person's name -- "Carol Haupt" is stored, "carol haupt" is what
    arrives to look it up. Every seeded PK and every lookup dict below goes
    through this so the two can never drift apart again."""
    return raw.strip().lower()


def seeded_password_hash(literal_username: str) -> str:
    """The stored hash for a demo account whose password equals its username,
    typed exactly as documented (e.g. "Carol Haupt", capitalized like a real
    name) -- salted with the NORMALIZED username (what login() actually
    receives), but hashing the password value AS TYPED, since only the
    username field gets lowercased in transit, never the password.

    For an already-lowercase literal_username (every pre-existing account:
    demorev, demodec, demoadmin, submitter) login_username() is a no-op, so
    this reduces to the exact hash those accounts have always had -- this is
    what makes the same helper safe to apply uniformly instead of only to
    the newly-renamed accounts."""
    return password_hash(login_username(literal_username), literal_username)


DEMO_USER_IDS = {
    "submitter": "USER-SUB-001",
    "demorev": "USER-REV-001",
    "demodec": "USER-DEC-001",
    "carol": "USER-TFL-001",
    "demoadmin": "USER-ADM-001",
    "jennifer": "USER-TFL-002",
    "lysa": "USER-TFL-003",
    "dmcarol": "USER-DML-001",
    "dmjennifer": "USER-DML-002",
    "dmlysa": "USER-DML-003",
}

# One Domain Lead per Task Force Lead (TFL-04). Each MIRRORS a lead: they open
# the same portfolio, the same requests, the same records -- and can act on
# none of it.
#
# `mirrors` is the Task Force Lead's user_id, and it is the whole mechanism:
# both this service's own scoping (`_effective_lead_user_id`) and the actor id
# relayed to the consolidated backend/ engine
# (`handler.py:_taskforce_engine_actor`) resolve through it, so a Domain Lead
# and their lead provably read one identical dataset rather than two
# separately-derived ones that could drift.
DOMAIN_LEAD_USERS = [
    ("dmcarol", "Domain Lead - Carol Haupt", "USER-TFL-001"),
    ("dmjennifer", "Domain Lead - Jennifer Hartman", "USER-TFL-002"),
    ("dmlysa", "Domain Lead - Lysa Rowe", "USER-TFL-003"),
]

DOMAIN_LEAD_MIRRORS: dict[str, str] = {username: mirrors for username, _n, mirrors in DOMAIN_LEAD_USERS}

# One reviewer account per governance team, username/password the person's
# own name -- matching how Task Force Lead identities work. Names are ported
# verbatim from backend/src/govhub/engine/reviewer/accounts.py's REVIEWER_NAMES, the single
# source of truth the real backend already uses to label reviewer work; kept
# here rather than imported because this service and app/ run as separate
# processes with no shared Python path (same reason taskforce_service.py
# ports its own LOB/BU option lists rather than importing them).
#
# Each entry also fixes which team this reviewer acts for -- see
# ux_actor_id() below, which is what makes a dispatched request actually
# reach the right team's reviewer instead of everyone landing on the same
# hardcoded default team.
# (username, person, team_id, team display name).
#
# `username` is one lowercase word naming the TEAM, not the person -- short
# enough to type at a demo, and all-lowercase so it survives LoginInput's
# username normalization with no casing trap (the password equals it exactly,
# and passwords are NOT normalized).
#
# The team display name matters separately: expand_user() uses it as the
# reviewer's `team`, and admin_teams() infers roster membership by
# fuzzy-matching that string against each configured team's name. Falling back
# to the role-wide ROLE_TEAMS["expert-reviewer"] ("Responsible AI") would make
# ALL 23 reviewers match TEAM-RAI and report a 24-member Responsible AI roster
# on the Admin screen -- invisible while exactly one reviewer account existed,
# wrong the moment real per-team accounts do.
REVIEWER_DEMO_USERS = [
    ("aipo", "Priya Raghunathan", "ai_program_office", "AI Program Office"),
    ("catalyst", "Demo Reviewer", "catalyst_lpac", "Catalyst - LPAC Business Unit Regulatory Review"),
    ("cloud", "Dana Okonkwo", "cloud_intake", "Cloud Intake / Adoption"),
    ("compliance", "Elena Vasquez", "compliance_technology", "Compliance - Technology"),
    ("comms", "Tom Bradley", "corporate_comms", "Corporate Communications"),
    ("due", "Aisha Rahman", "data_use_enablement", "Data Use Enablement (DUE)"),
    ("edom", "Greg Sullivan", "edom", "EDOM"),
    ("architecture", "Nina Chowdhury", "enterprise_architecture", "Enterprise Architecture"),
    ("esg", "Robert Klein", "enterprise_standards_governance", "Enterprise Standards Governance (ESG)"),
    ("federal", "Carla Mendes", "fgs_fep_wellpoint", "FGS / FEP / WellPoint Federal"),
    ("legaldata", "Jonathan Pierce", "legal_data_gov_privacy", "Legal - Data Governance & Privacy"),
    ("legalai", "Meera Krishnan", "legal_technology_ai", "Legal - Technology-AI"),
    ("legalcommercial", "David Osei", "legal_tech_commercialization", "Legal - Technology-Commercialization"),
    ("legalnovel", "Hannah Whitfield", "legal_tech_new_novel", "Legal - Technology-Novel or High Risk Tech"),
    ("oagc", "Rajiv Menon", "oagc", "Offshore Advisory and Governance Committee (OAGC)"),
    ("onprem", "Stefan Lindqvist", "on_prem_hosting", "On-Prem / Private Hosting"),
    ("occo", "Yolanda Price", "occo", "Outbound Comm Compliance (OCCO)"),
    ("privacy", "Miriam Fontaine", "privacy", "Privacy (PIA)"),
    ("procurement", "Kevin Duarte", "procurement", "Procurement / Legal-Procurement"),
    ("rai", "Sofia Almeida", "responsible_ai", "Responsible AI (RAI)"),
    ("infosec", "Daniel Osei", "sec_infosec_office", "Security - Information Security Office"),
    ("pci", "Andre Lambert", "sec_pci", "Security - Payment Card Industry (PCI)"),
    ("vsrm", "Rachel Torres", "sec_vsrm", "Security - Vendor Security Risk Management (VSRM)"),
]

# normalized username -> team_id, and the reverse DEMO_USER_IDS entries, both
# derived from REVIEWER_DEMO_USERS so the two can never drift out of sync
# with each other. Keyed by login_username(name), not the literal name, for
# the same reason DEMO_USER_IDS's TFL entries are above -- ux_actor_id()
# looks this up against the ALREADY-NORMALIZED username on the resolved
# account, which only ever matches a lowercased key.
REVIEWER_TEAM_BY_NAME: dict[str, str] = {username: team_id for username, _n, team_id, _t in REVIEWER_DEMO_USERS}
REVIEWER_TEAM_LABEL: dict[str, str] = {username: label for username, _n, _tid, label in REVIEWER_DEMO_USERS}
DEMO_USER_IDS.update({username: f"USER-REV-{team_id.upper()}" for username, _n, team_id, _t in REVIEWER_DEMO_USERS})

ROLE_TEAMS = {
    "request-owner": "Request ownership",
    "expert-reviewer": "Responsible AI",
    "decision-owner": "Enterprise Governance",
    "taskforce-lead": "Task Force Lead",
    "domain-lead": "Domain Lead",
    "administrator": "Administration",
}

ROUTES = [
    ("PKG-RAI-001", "TEAM-RAI", "Responsible AI (RAI)", "APPROVE", "NOTIFIED", "USER-REV-001", "Credo assessment", 10),
    ("PKG-COMP-001", "TEAM-COMP", "Compliance-Tech", "APPROVE", "DECIDED", None, "Regulated workflow review", 12),
    ("PKG-PRIV-001", "TEAM-PRIV", "Privacy", "APPROVE", "DECIDED", None, "Privacy impact review", 15),
    ("PKG-INFO-001", "TEAM-INFO", "InfoSec-Office", "APPROVE", "DECIDED", None, "Security risk review", 15),
    ("PKG-EA-001", "TEAM-EA", "Enterprise Architecture", "INFORMED", "ACKNOWLEDGED", None, "Architecture visibility", 0),
    ("PKG-ESG-001", "TEAM-ESG", "ESG", "APPROVE", "DECIDED", None, "ESG Request process", 10),
    ("PKG-CAT-001", "TEAM-CAT", "Catalyst", "INFORMED", "ACKNOWLEDGED", None, "Portfolio visibility", 0),
    ("PKG-VSRM-001", "TEAM-VSRM", "InfoSec-VSRM", "APPROVE", "DECIDED", None, "Vendor security review", 12),
    ("PKG-OAGC-001", "TEAM-OAGC", "OAGC", "APPROVE", "DECIDED", None, "Offshore form", 10),
]

ANSWERS = [
    ("GI.1", "Which type of governance request are you submitting?", "AI production", "typed", 100),
    ("GI.2", "What is the project or solution name?", "AI Prior Authorization Assistant", "typed", 100),
    ("GI.3", "What permission or action is requested?", "Approval to launch a production AI assistant for utilization-management nurses.", "extracted", 94),
    ("GI.4", "Describe the business objective and workflow.", "Prepare policy-grounded prior-authorization summaries for nurse review; nurses retain authority for every determination.", "extracted", 96),
    ("GI.5", "Who is affected and what is the operational impact?", "Utilization-management nurses, members, and providers; no automated adverse determination is permitted.", "typed", 100),
    ("GI.6", "Does the request use AI, ML, or an LLM?", "Yes - a retrieval-augmented LLM produces draft summaries with cited sources.", "extracted", 91),
    ("GI.7", "Describe the model, capability, and decision role.", "Claude through EHAP; assistive summarization only; human-in-the-loop for all decisions.", "inferred", 88),
    ("GI.8", "What data is used?", "Member clinical and authorization data inside approved Elevance systems; no PHI is sent through the model path.", "extracted", 93),
    ("GI.9", "Describe hosting, vendor, and offshore scope.", "Elevance AWS; approved vendor model via EHAP; limited offshore engineering support under the Offshore form.", "extracted", 90),
    ("GI.10", "Describe identity and security controls.", "SSO, MFA, least privilege, managed service identities, prompt-injection controls, logging, and rollback.", "extracted", 92),
    ("GI.11", "Who owns the request and target date?", "Anikait Kadamb; business and technical owners assigned; production target September 15, 2026.", "typed", 100),
    ("GI.12", "What prior reviews and architecture evidence exist?", "Architecture diagram, model card, evaluation report, threat model, monitoring plan, ESG Request, and Offshore form attached.", "extracted", 95),
]

EVIDENCE = [
    ("EVD-001", "Solution architecture.pdf", "Architecture", "VERIFIED", "System boundary, integrations, model path, and human authority are visible."),
    ("EVD-002", "Model card and evaluation.pdf", "Responsible AI", "VERIFIED", "Performance, fairness, explainability, and limitation evidence included."),
    ("EVD-003", "Security threat model.pdf", "Information Security", "VERIFIED", "Prompt injection, access, logging, monitoring, and rollback controls covered."),
    ("EVD-004", "Monitoring and incident plan.docx", "Operations", "VERIFIED", "Quarterly review, drift triggers, escalation, and kill-switch ownership documented."),
    ("EVD-005", "Data retention standard.pdf", "Privacy", "VERIFIED", "Prompt and generated-summary retention limited to 30 days."),
]


def now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def add_days(value: str, days: int) -> str:
    return (parse_iso(value) + timedelta(days=days)).isoformat().replace("+00:00", "Z")


def add_business_days(value: str | datetime, days: int) -> str:
    current = parse_iso(value) if isinstance(value, str) else value
    step = 1 if days >= 0 else -1
    remaining = abs(days)
    while remaining:
        current += timedelta(days=step)
        if current.weekday() < 5:
            remaining -= 1
    return current.isoformat().replace("+00:00", "Z")


def business_days_between(start: str | datetime, end: str | datetime) -> int:
    first = parse_iso(start) if isinstance(start, str) else start
    second = parse_iso(end) if isinstance(end, str) else end
    if second < first:
        return -business_days_between(second, first)
    cursor = first.date()
    finish = second.date()
    count = 0
    while cursor < finish:
        cursor += timedelta(days=1)
        if cursor.weekday() < 5:
            count += 1
    return count


def password_hash(username: str, password: str) -> str:
    return hashlib.scrypt(password.encode(), salt=f"govhub-review-demo:{username}".encode(), n=2**14, r=8, p=1, dklen=32).hex()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class GovHubService:
    def __init__(self, table):
        self.table = table
        self.demo_reporting = DemoReportingService(table)
        self.govai_agent = GeminiGovAIChatAgent()

    def seed(self, force: bool = False) -> None:
        if force:
            self.table.reset()
        has_requests = bool(self.table.find(entity_type="REQUEST"))
        submitted_at = (datetime.now(UTC) - timedelta(days=3)).isoformat().replace("+00:00", "Z")
        items: list[dict[str, Any]] = []
        for username, name, role in DEMO_USERS:
            stored_username = login_username(username)
            self.table.put({
                "PK": f"USERNAME#{stored_username}", "SK": "PROFILE", "entity_type": "USER",
                "username": stored_username, "name": name, "password": seeded_password_hash(username), "role": role,
            })
        for username, name, _mirrors in DOMAIN_LEAD_USERS:
            stored_username = login_username(username)
            self.table.put({
                "PK": f"USERNAME#{stored_username}", "SK": "PROFILE", "entity_type": "USER",
                "username": stored_username, "name": name,
                "password": seeded_password_hash(username), "role": "domain-lead",
            })
        for username, name, _team_id, _label in REVIEWER_DEMO_USERS:
            stored_username = login_username(username)
            self.table.put({
                "PK": f"USERNAME#{stored_username}", "SK": "PROFILE", "entity_type": "USER",
                "username": stored_username, "name": name, "password": seeded_password_hash(username), "role": "expert-reviewer",
            })
        if has_requests:
            return
        items.append({
            "PK": "REQUEST#REQ-2026-0182", "SK": "META", "entity_type": "REQUEST",
            "request_id": "REQ-2026-0182", "title": "AI Prior Authorization Assistant",
            "request_type": "AI production", "status": "IN_REVIEW", "submitter_user_id": "USER-SUB-001",
            "business_unit": "Carelon Clinical Operations", "complexity_tier": "HIGH", "risk_tier": "HIGH",
            "created_at": submitted_at, "submitted_at": submitted_at, "overall_due_date": add_days(submitted_at, 90),
            "version": 1, "final_decision": None, "final_decided_by": None, "final_decided_at": None,
        })
        for package_id, team_id, team_name, role, status, assignee, path, sla_days in ROUTES:
            informed = role == "INFORMED"
            decided = status == "DECIDED"
            decision = "ACKNOWLEDGED" if informed else ("APPROVED_CONDITIONS" if team_id in {"TEAM-PRIV", "TEAM-INFO"} else "APPROVED") if decided else None
            items.append({
                "PK": "REQUEST#REQ-2026-0182", "SK": f"PACKAGE#{package_id}", "entity_type": "TEAM_PACKAGE",
                "package_id": package_id, "request_id": "REQ-2026-0182", "team_id": team_id, "team_name": team_name,
                "role": role, "status": status, "assignee_user_id": assignee, "activated_by": path,
                "queue_entered_at": submitted_at, "due_date": None if informed else add_days(submitted_at, sla_days),
                "clock_state": "STOPPED" if informed or decided else "RUNNING", "decision": decision,
                "decided_by": f"{team_name} reviewer" if decided else "SYSTEM" if informed else None,
                "decided_at": add_days(submitted_at, 1) if decided or informed else None,
                "rationale": "Package delivered for visibility; no decision or SLA is required." if informed else f"{team_name} completed its accountable review." if decided else None,
            })
        for index, (code, question, value, source, score) in enumerate(ANSWERS, 1):
            items.append({
                "PK": "REQUEST#REQ-2026-0182", "SK": f"ANSWER#{code}", "entity_type": "ANSWER",
                "answer_id": f"ANS-{index:03d}", "request_id": "REQ-2026-0182", "question_code": code,
                "question_text": question, "value": value, "source": source, "relevance_score": score,
                "confirmed_by": "USER-SUB-001", "confirmed_at": submitted_at,
            })
        for evidence_id, name, category, status, summary in EVIDENCE:
            items.append({
                "PK": "REQUEST#REQ-2026-0182", "SK": f"EVIDENCE#{evidence_id}", "entity_type": "EVIDENCE",
                "evidence_id": evidence_id, "request_id": "REQ-2026-0182", "name": name,
                "category": category, "status": status, "summary": summary, "required": True,
            })
        self.table.batch_put(items)
        self.audit("REQ-2026-0182", "USER-SUB-001", "REQUEST_SUBMITTED", "REQ-2026-0182", "Submitter confirmed 12 answers and sealed the package.")
        self.audit("REQ-2026-0182", "SYSTEM", "CRITERIA_EVALUATED", "REQ-2026-0182", "Versioned criteria activated seven approval packages and two informed packages.")
        self.audit("REQ-2026-0182", "SYSTEM", "PACKAGES_DISPATCHED", "REQ-2026-0182", "All nine complete packages entered their queues together; decision-bearing clocks started.")
        for route in ROUTES:
            if route[4] == "DECIDED":
                self.audit("REQ-2026-0182", f"{route[2]} reviewer", "TEAM_DECISION_RECORDED", route[0], f"{route[2]} recorded its decision.")

    def public_user(self, user: dict[str, Any]) -> dict[str, Any]:
        role_labels = {
            "request-owner": "Request owner", "expert-reviewer": "Responsible AI reviewer",
            "decision-owner": "Governance Decision Owner", "taskforce-lead": "Task Force Lead",
            "domain-lead": "Domain Lead (view only)",
            "administrator": "GovHub administrator",
        }
        if "workspace_id" not in user:
            user = self.expand_user(user)
        initials = "".join(part[0] for part in user["name"].split())[:2].upper()
        return {
            "userId": user["user_id"], "username": user["username"], "name": user["name"],
            "initials": initials, "role": user["role"],
            "roleLabel": (
                f"{REVIEWER_TEAM_LABEL[user['username']]} Reviewer"
                if user["username"] in REVIEWER_TEAM_LABEL
                else role_labels.get(user["role"], user["role"])
            ),
            "workspaceId": user["workspace_id"], "team": user["team"],
            "active": user.get("active", True),
            "teamIds": user.get("team_ids", []),
            "productManagerTeamIds": user.get("product_manager_team_ids", []),
            "capabilities": ROLE_CAPABILITIES.get(user["role"], []),
        }

    def ux_actor_id(self, user: dict[str, Any]) -> str:
        """Resolve the UX engine identity without returning it to the browser.

        A reviewer logged in as one of REVIEWER_DEMO_USERS resolves to THEIR
        OWN team's actor id (reviewer:<team_id>) -- this is what makes a
        dispatched request actually land on the correct governance team's
        page instead of every reviewer login sharing one hardcoded team.
        Anyone else in the "reviewer" workspace (demorev, kept for backward
        compatibility) falls through to the old single-team default."""
        if "workspace_id" not in user:
            user = self.expand_user(user)
        if user["workspace_id"] == "reviewer":
            team_id = REVIEWER_TEAM_BY_NAME.get(user["username"])
            if team_id:
                return f"reviewer:{team_id}"
        actor_ids = {
            "submitter": os.getenv("GOVHUB_SUBMITTER_ACTOR_ID", "submitter:demo"),
            "reviewer": os.getenv("GOVHUB_REVIEWER_ACTOR_ID", "reviewer:catalyst_lpac"),
        }
        actor_id = actor_ids.get(user["workspace_id"])
        if not actor_id:
            raise ApiError(403, "This workspace does not use the UX engine")
        return actor_id

    def _person_profile(self, username: str) -> dict[str, Any] | None:
        return self.table.get(f"ADMIN#PERSON#{username}", "STATE")

    def expand_user(self, user: dict[str, Any], profile: dict[str, Any] | None = None) -> dict[str, Any]:
        username = user["username"]
        if profile is None:
            profile = self._person_profile(username) or {}
        return {
            **user,
            "user_id": DEMO_USER_IDS.get(username, f"USER-{username.upper()}"),
            "display_name": user["name"],
            "workspace_id": ROLE_WORKSPACES[user["role"]],
            # A per-team reviewer carries THEIR OWN team name. ROLE_TEAMS is a
            # single label for the whole role ("Responsible AI"), which
            # admin_teams() fuzzy-matches into TEAM-RAI's roster -- with 23 real
            # reviewers that would report every one of them as an RAI member.
            "team": REVIEWER_TEAM_LABEL.get(username) or ROLE_TEAMS[user["role"]],
            "active": bool(profile.get("active", True)),
            "team_ids": list(profile.get("team_ids", [])),
            "product_manager_team_ids": list(profile.get("product_manager_team_ids", [])),
            "profile_configured": bool(profile),
        }

    def users(self) -> list[dict[str, Any]]:
        profiles = {
            profile["username"]: profile
            for profile in self.table.find(entity_type="ADMIN_PERSON_PROFILE")
        }
        return [
            self.expand_user(user, profiles.get(user["username"], {}))
            for user in self.table.find(entity_type="USER")
        ]

    @staticmethod
    def _team_name_matches(user_team: str, configured_team: str) -> bool:
        def normalized(value: str) -> str:
            return "".join(character for character in value.lower() if character.isalnum())
        first = normalized(user_team)
        second = normalized(configured_team)
        return bool(first and second and (first in second or second in first))

    @staticmethod
    def _default_tiered_sla(default_days: int) -> dict[str, int]:
        return {
            "LOW": default_days,
            "MEDIUM": min(365, max(default_days, default_days * 2)),
            "HIGH": min(365, max(default_days, default_days * 3)),
        }

    def _ensure_admin_reference_data(self) -> None:
        marker = self.table.get("CONFIG#ADMIN_TRIGGER_MAPPING", "IMPORT")
        if marker and int(marker.get("import_version") or 0) >= ADMIN_REFERENCE_VERSION:
            return
        configured = os.getenv("GOVHUB_TRIGGER_MAPPING_WORKBOOK")
        # The default pointed one directory ABOVE the repo, at a filename
        # with a date suffix ("-07092026.xlsx") that was never the real
        # file's name. It silently no-op'd on every call — `is_file()` below
        # returns False, nothing is logged, and Trigger Mapping just renders
        # empty forever. This is the real, tracked workbook, so a fresh clone
        # gets it too.
        workbook = Path(configured) if configured else (
            DOCS_DIR / "OneDrive_1_7-29-2026"
            / "Gov Team Reqs by Service Catalog Types.xlsx"
        )
        if not workbook.is_file():
            return
        imported = read_trigger_mapping(workbook)
        imported_at = now_iso()
        items: list[dict[str, Any]] = []
        for team in imported["teams"]:
            items.append({
                "PK": f"ADMIN#TEAM#{team['id']}", "SK": "STATE", "entity_type": "ADMIN_TEAM",
                "team_id": team["id"], "team_name": team["name"], "source_sheet": team["sourceSheet"],
                "default_sla_days": team["defaultSlaDays"], "tiered_sla_days": team["tieredSlaDays"],
                "sla_unit": team.get("slaUnit"), "sla_status": team.get("slaStatus", "CONFIGURED"),
                "managed_by": "WORKBOOK_IMPORT", "imported_at": imported_at,
            })
        for question in imported["questions"]:
            items.append({
                "PK": f"ADMIN#QUESTION#{question['id']}", "SK": "STATE", "entity_type": "ADMIN_QUESTION",
                "question_id": question["id"], "text": question["text"],
                "source_sheets": question["sourceSheets"], "created_at": imported_at, "created_by": "WORKBOOK_IMPORT",
            })
        for team_id, question_ids in imported["mappings"].items():
            items.extend({
                "PK": "ADMIN#TRIGGER_MAPPING", "SK": f"{team_id}#{question_id}",
                "entity_type": "ADMIN_TRIGGER_MAPPING", "team_id": team_id,
                "question_id": question_id, "updated_at": imported_at, "updated_by": "WORKBOOK_IMPORT",
            } for question_id in question_ids)
        items.append({
            "PK": "CONFIG#ADMIN_TRIGGER_MAPPING", "SK": "IMPORT", "entity_type": "ADMIN_TRIGGER_IMPORT",
            "source": imported["source"], "team_count": len(imported["teams"]),
            "question_count": len(imported["questions"]), "mapping_count": sum(len(values) for values in imported["mappings"].values()),
            "import_version": ADMIN_REFERENCE_VERSION, "imported_at": imported_at,
        })
        with self.table.transaction():
            for stale in self.table.find(entity_type="ADMIN_TEAM"):
                if stale.get("managed_by") == "WORKBOOK_IMPORT" or stale.get("source_sheet"):
                    self.table.delete(stale["PK"], stale["SK"])
            for stale in self.table.find(entity_type="ADMIN_TRIGGER_MAPPING"):
                if stale.get("updated_by") == "WORKBOOK_IMPORT":
                    self.table.delete(stale["PK"], stale["SK"])
            self.table.batch_put(items)

    def _admin_team_catalog(self) -> list[dict[str, Any]]:
        self._ensure_admin_reference_data()
        teams: dict[str, dict[str, Any]] = {}
        for package in self.table.find(entity_type="TEAM_PACKAGE"):
            team_id = package.get("team_id")
            if not team_id:
                continue
            entry = teams.setdefault(team_id, {
                "id": team_id,
                "name": package.get("team_name") or team_id,
                "packages": [],
            })
            entry["packages"].append(package)
            if package.get("team_name"):
                entry["name"] = package["team_name"]
        for configured in self.table.find(entity_type="ADMIN_TEAM"):
            entry = teams.setdefault(configured["team_id"], {
                "id": configured["team_id"], "name": configured["team_name"], "packages": [],
            })
            entry.update({
                "name": configured["team_name"],
                "source_sheet": configured.get("source_sheet"),
                "imported_default_sla_days": configured.get("default_sla_days"),
                "imported_tiered_sla_days": configured.get("tiered_sla_days"),
                "imported_sla_unit": configured.get("sla_unit"),
                "imported_sla_status": configured.get("sla_status"),
            })
        return sorted(teams.values(), key=lambda item: item["name"].lower())

    def _admin_team_or_404(self, team_id: str) -> dict[str, Any]:
        team = next((item for item in self._admin_team_catalog() if item["id"] == team_id), None)
        if not team:
            raise ApiError(404, "Governance team not found")
        return team

    def _admin_team_config(self, team_id: str) -> dict[str, Any] | None:
        return self.table.get(f"CONFIG#ADMIN_TEAM#{team_id}", "STATE")

    def _default_admin_questions(self, team_id: str, answers: list[dict[str, Any]] | None = None) -> list[dict[str, str]]:
        # THE REAL SOURCE, checked first. `governance_team_questions` bridges
        # this team id to backend/src/govhub/engine/seed/teams.json — the file that actually
        # decides what a submitter is asked and a reviewer sees — via the
        # workbook sheet tab both sides were independently transcribed from.
        # `None` means this admin id was never in that workbook at all (an ad
        # hoc team, say); ONLY then do we fall back to guessing a
        # questionnaire from whatever answers happen to be on record. A `[]`
        # from the bridge is a real, empty answer and must not fall through —
        # a team the workbook gave no team-specific questions should show
        # none, not a guess built from stray history.
        from govhub.workspace.services.governance_source import governance_team_questions

        real = governance_team_questions(team_id)
        if real is not None:
            return real

        by_id: dict[str, dict[str, str]] = {}
        candidates = answers if answers is not None else self.table.find(entity_type="TEAM_ANSWER", team_id=team_id)
        for index, answer in enumerate((item for item in candidates if item.get("team_id") == team_id), 1):
            question_id = str(answer.get("question_code") or f"QUESTION-{index:03d}").strip()
            text = str(answer.get("question_text") or "").strip()
            if text and question_id not in by_id:
                by_id[question_id] = {"id": question_id, "text": text}
        return sorted(by_id.values(), key=lambda item: item["id"])

    @staticmethod
    def _default_admin_sla(packages: list[dict[str, Any]]) -> int:
        values = [int(package["sla_days"]) for package in packages if int(package.get("sla_days") or 0) > 0]
        if not values:
            return 30
        frequencies = {value: values.count(value) for value in set(values)}
        return sorted(frequencies, key=lambda value: (-frequencies[value], value))[0]

    def _admin_team_payload(
        self,
        team: dict[str, Any],
        *,
        include_detail: bool,
        config: dict[str, Any] | None = None,
        answers: list[dict[str, Any]] | None = None,
        people: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if config is None:
            config = self._admin_team_config(team["id"]) or {}
        questions = config.get("questions")
        if questions is None:
            questions = self._default_admin_questions(team["id"], answers)
        if "default_sla_days" in config:
            default_value = config.get("default_sla_days")
        elif "imported_default_sla_days" in team:
            default_value = team.get("imported_default_sla_days")
        else:
            default_value = self._default_admin_sla(team["packages"])
        default_sla = int(default_value) if default_value not in {None, ""} else None
        if "tiered_sla_days" in config:
            raw_tiered = config.get("tiered_sla_days") or {}
        elif "imported_tiered_sla_days" in team:
            raw_tiered = team.get("imported_tiered_sla_days") or {}
        else:
            raw_tiered = self._default_tiered_sla(default_sla or 30)
        tiered_sla = {
            key: int(raw_tiered.get(key) or raw_tiered.get(key.lower()))
            if (raw_tiered.get(key) or raw_tiered.get(key.lower())) not in {None, ""}
            else default_sla
            for key in ("LOW", "MEDIUM", "HIGH")
        }
        sla_unit = config.get("sla_unit") or team.get("imported_sla_unit")
        if not sla_unit and default_sla is not None:
            sla_unit = "BUSINESS_DAYS"
        sla_status = "CONFIGURED" if default_sla is not None and sla_unit else (team.get("imported_sla_status") or "TBD")
        members = []
        for person in (people if people is not None else self.users()):
            explicitly_assigned = team["id"] in person.get("team_ids", [])
            inferred = not person.get("profile_configured") and self._team_name_matches(person.get("team", ""), team["name"])
            if not explicitly_assigned and not inferred:
                continue
            member = self.public_user(person)
            member["isProductManager"] = team["id"] in person.get("product_manager_team_ids", [])
            members.append(member)
        members.sort(key=lambda item: (not item["isProductManager"], item["name"].lower()))
        product_manager = next((member for member in members if member["isProductManager"]), None)
        versions = sorted(
            self.table.find(entity_type="ADMIN_QUESTION_VERSION", team_id=team["id"]),
            key=lambda item: int(item.get("version", 0)), reverse=True,
        )
        payload = {
            "id": team["id"],
            "name": team["name"],
            "memberCount": len(members),
            "questionCount": len(questions),
            "policyCount": len(self.table.find(entity_type="ADMIN_POLICY", team_id=team["id"])),
            "defaultSlaDays": default_sla,
            "tieredSlaDays": tiered_sla,
            "slaUnit": sla_unit,
            "slaStatus": sla_status,
            "productManager": product_manager,
            "currentQuestionVersion": int(config.get("current_question_version") or (versions[0]["version"] if versions else 1)),
            "updatedAt": config.get("updated_at"),
            "updatedBy": config.get("updated_by"),
        }
        if include_detail:
            payload.update({
                "members": members, "questions": questions,
                "questionVersions": [{
                    "version": item["version"], "questions": item.get("questions", []),
                    "createdAt": item.get("created_at"), "createdBy": item.get("created_by"),
                } for item in versions],
            })
        return payload

    def admin_teams(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        self.require_role(user, "administrator")
        configs = {item["team_id"]: item for item in self.table.find(entity_type="ADMIN_TEAM_CONFIG")}
        answers = self.table.find(entity_type="TEAM_ANSWER")
        people = self.users()
        return [
            self._admin_team_payload(
                team,
                include_detail=False,
                config=configs.get(team["id"], {}),
                answers=answers,
                people=people,
            )
            for team in self._admin_team_catalog()
        ]

    def admin_team(self, user: dict[str, Any], team_id: str) -> dict[str, Any]:
        self.require_role(user, "administrator")
        return self._admin_team_payload(self._admin_team_or_404(team_id), include_detail=True)

    def create_admin_team(self, user: dict[str, Any], name: str, default_days: int, sla_unit: str) -> dict[str, Any]:
        self.require_role(user, "administrator")
        cleaned_name = " ".join(name.split())
        catalog = self._admin_team_catalog()
        if any(item["name"].casefold() == cleaned_name.casefold() for item in catalog):
            raise ApiError(409, "A governance team with that name already exists")
        if not 1 <= default_days <= 365:
            raise ApiError(422, "Default team SLA must be between 1 and 365 days")
        if sla_unit not in {"BUSINESS_DAYS", "CALENDAR_DAYS"}:
            raise ApiError(422, "SLA unit must be business days or calendar days")
        base_id = re.sub(r"[^A-Z0-9]+", "-", cleaned_name.upper()).strip("-")[:64] or "NEW"
        team_id = f"TEAM-{base_id}"
        existing_ids = {item["id"] for item in catalog}
        suffix = 2
        while team_id in existing_ids:
            team_id = f"TEAM-{base_id[:60]}-{suffix}"
            suffix += 1
        created_at = now_iso()
        self.table.put({
            "PK": f"ADMIN#TEAM#{team_id}", "SK": "STATE", "entity_type": "ADMIN_TEAM",
            "team_id": team_id, "team_name": cleaned_name, "source_sheet": None,
            "default_sla_days": default_days,
            "tiered_sla_days": {"LOW": default_days, "MEDIUM": default_days, "HIGH": default_days},
            "sla_unit": sla_unit, "sla_status": "CONFIGURED", "managed_by": "ADMIN",
            "created_at": created_at, "created_by": user["user_id"],
        }, if_absent=True)
        return self.admin_team(user, team_id)

    def _save_admin_team_config(self, user: dict[str, Any], team: dict[str, Any], **changes: Any) -> dict[str, Any]:
        default_sla = team.get("imported_default_sla_days") if "imported_default_sla_days" in team else self._default_admin_sla(team["packages"])
        imported_tiers = team.get("imported_tiered_sla_days")
        current = self._admin_team_config(team["id"]) or {
            "PK": f"CONFIG#ADMIN_TEAM#{team['id']}",
            "SK": "STATE",
            "entity_type": "ADMIN_TEAM_CONFIG",
            "team_id": team["id"],
            "team_name": team["name"],
            "questions": self._default_admin_questions(team["id"]),
            "default_sla_days": default_sla,
            "tiered_sla_days": imported_tiers if imported_tiers is not None else self._default_tiered_sla(default_sla or 30),
            "sla_unit": team.get("imported_sla_unit") or "BUSINESS_DAYS",
        }
        current.update(changes)
        current.update({"updated_at": now_iso(), "updated_by": user["user_id"]})
        self.table.put(current)
        return self._admin_team_payload(team, include_detail=True)

    def update_admin_team_questions(self, user: dict[str, Any], team_id: str, questions: list[dict[str, Any]]) -> dict[str, Any]:
        self.require_role(user, "administrator")
        team = self._admin_team_or_404(team_id)
        cleaned: list[dict[str, str]] = []
        used_ids: set[str] = set()
        for index, question in enumerate(questions, 1):
            text = str(question.get("text") or "").strip()
            if not text:
                continue
            base_id = str(question.get("id") or f"QUESTION-{index:03d}").strip()
            question_id = base_id
            suffix = 2
            while question_id in used_ids:
                question_id = f"{base_id}-{suffix}"
                suffix += 1
            used_ids.add(question_id)
            cleaned.append({"id": question_id, "text": text})
        config = self._admin_team_config(team_id) or {}
        versions = self.table.find(entity_type="ADMIN_QUESTION_VERSION", team_id=team_id)
        with self.table.transaction():
            if not versions:
                baseline = config.get("questions")
                if baseline is None:
                    baseline = self._default_admin_questions(team_id)
                self.table.put({
                    "PK": f"CONFIG#ADMIN_TEAM#{team_id}", "SK": "QUESTION_VERSION#0001",
                    "entity_type": "ADMIN_QUESTION_VERSION", "team_id": team_id, "version": 1,
                    "questions": baseline, "created_at": config.get("updated_at") or now_iso(),
                    "created_by": config.get("updated_by") or "SYSTEM_BASELINE",
                })
                current_version = 1
            else:
                current_version = max(int(item.get("version", 0)) for item in versions)
            next_version = current_version + 1
            self.table.put({
                "PK": f"CONFIG#ADMIN_TEAM#{team_id}", "SK": f"QUESTION_VERSION#{next_version:04d}",
                "entity_type": "ADMIN_QUESTION_VERSION", "team_id": team_id, "version": next_version,
                "questions": cleaned, "created_at": now_iso(), "created_by": user["user_id"],
            })
            for question in cleaned:
                library = self._upsert_question_library(user, question["text"], source_team_id=team_id)
                self.table.put({
                    "PK": "ADMIN#TRIGGER_MAPPING", "SK": f"{team_id}#{library['id']}",
                    "entity_type": "ADMIN_TRIGGER_MAPPING", "team_id": team_id, "question_id": library["id"],
                    "updated_at": now_iso(), "updated_by": user["user_id"],
                })
            result = self._save_admin_team_config(
                user, team, questions=cleaned, current_question_version=next_version,
            )

        # Outside the transaction, on the way out, once the save is durable.
        # `config` (captured above, before this edit) is the team's questions
        # as they stood before THIS save — which, thanks to
        # _default_admin_questions checking the real catalogue first, is
        # either a prior admin edit or the real governance questionnaire,
        # never a guess. Never blocks the response: notify_questionnaire_published
        # swallows its own failures.
        from govhub.workspace.services.governance_notify import notify_questionnaire_published

        notify_questionnaire_published(
            admin_team_id=team_id, team_name=team["name"], version=next_version,
            before=config.get("questions") or self._default_admin_questions(team_id),
            after=cleaned,
        )
        return result

    def update_admin_team_sla(self, user: dict[str, Any], team_id: str, days: int) -> dict[str, Any]:
        self.require_role(user, "administrator")
        if days < 1 or days > 365:
            raise ApiError(422, "Default team SLA must be between 1 and 365 days")
        team = self._admin_team_or_404(team_id)
        return self._save_admin_team_config(user, team, default_sla_days=days)

    def update_admin_team_tiered_sla(self, user: dict[str, Any], team_id: str, default_days: int, tiers: dict[str, int], sla_unit: str | None = None) -> dict[str, Any]:
        self.require_role(user, "administrator")
        values = {key.upper(): int(value) for key, value in tiers.items()}
        if set(values) != {"LOW", "MEDIUM", "HIGH"} or not 1 <= default_days <= 365:
            raise ApiError(422, "Default and tiered team SLA values are required")
        if not 1 <= values["LOW"] <= values["MEDIUM"] <= values["HIGH"] <= 365:
            raise ApiError(422, "Tiered SLA values must increase from Low to Medium to High")
        team = self._admin_team_or_404(team_id)
        unit = sla_unit or self._admin_team_payload(team, include_detail=False).get("slaUnit") or "BUSINESS_DAYS"
        if unit not in {"BUSINESS_DAYS", "CALENDAR_DAYS"}:
            raise ApiError(422, "SLA unit must be business days or calendar days")
        return self._save_admin_team_config(
            user, team, default_sla_days=default_days, tiered_sla_days=values,
            sla_unit=unit, sla_status="CONFIGURED",
        )

    def _validate_team_ids(self, team_ids: list[str]) -> list[str]:
        valid = {team["id"] for team in self._admin_team_catalog()}
        unknown = sorted(set(team_ids) - valid)
        if unknown:
            raise ApiError(422, f"Unknown governance team: {unknown[0]}")
        return list(dict.fromkeys(team_ids))

    def _write_person_profile(self, user: dict[str, Any], username: str, active: bool, team_ids: list[str], product_manager_team_ids: list[str]) -> None:
        team_ids = self._validate_team_ids(team_ids)
        product_manager_team_ids = self._validate_team_ids(product_manager_team_ids)
        if not set(product_manager_team_ids) <= set(team_ids):
            raise ApiError(422, "A product manager must also be a member of that team")
        now = now_iso()
        current = self._person_profile(username) or {}
        claimed_pm = set(product_manager_team_ids)
        for other in self.table.find(entity_type="ADMIN_PERSON_PROFILE"):
            if other.get("username") == username:
                continue
            other_pm = set(other.get("product_manager_team_ids", []))
            if other_pm & claimed_pm:
                other["product_manager_team_ids"] = sorted(other_pm - claimed_pm)
                other.update({"updated_at": now, "updated_by": user["user_id"]})
                self.table.put(other)
        self.table.put({
            "PK": f"ADMIN#PERSON#{username}", "SK": "STATE", "entity_type": "ADMIN_PERSON_PROFILE",
            "username": username, "active": active, "team_ids": team_ids,
            "product_manager_team_ids": product_manager_team_ids,
            "created_at": current.get("created_at") or now, "updated_at": now, "updated_by": user["user_id"],
        })

    def admin_users(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        self.require_role(user, "administrator")
        return sorted((self.public_user(item) for item in self.users()), key=lambda item: (not item["active"], item["name"].lower()))

    def create_admin_person(self, user: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
        self.require_role(user, "administrator")
        username = values["username"].strip().lower()
        if self.table.get(f"USERNAME#{username}", "PROFILE"):
            raise ApiError(409, "That username already exists")
        with self.table.transaction():
            try:
                self.table.put({
                    "PK": f"USERNAME#{username}", "SK": "PROFILE", "entity_type": "USER",
                    "username": username, "name": values["name"].strip(),
                    "password": password_hash(username, values["password"]), "role": values["role"],
                }, if_absent=True)
            except ConditionalWriteError as error:
                raise ApiError(409, "That username already exists") from error
            self._write_person_profile(
                user, username, True, values.get("team_ids", []), values.get("product_manager_team_ids", []),
            )
        return self.public_user(self.user_by_username(username))

    def update_admin_person(self, user: dict[str, Any], username: str, values: dict[str, Any]) -> dict[str, Any]:
        self.require_role(user, "administrator")
        username = username.strip().lower()
        existing = self.table.get(f"USERNAME#{username}", "PROFILE")
        if not existing:
            raise ApiError(404, "Person not found")
        if username == user["username"] and not values.get("active", True):
            raise ApiError(409, "You cannot deactivate your own signed-in account")
        with self.table.transaction():
            existing.update({"name": values["name"].strip(), "role": values["role"]})
            if values.get("password"):
                existing["password"] = password_hash(username, values["password"])
            self.table.put(existing)
            self._write_person_profile(
                user, username, bool(values.get("active", True)),
                values.get("team_ids", []), values.get("product_manager_team_ids", []),
            )
        return self.public_user(self.user_by_username(username))

    def update_admin_team_members(self, user: dict[str, Any], team_id: str, usernames: list[str], product_manager_username: str | None) -> dict[str, Any]:
        self.require_role(user, "administrator")
        self._admin_team_or_404(team_id)
        selected = set(usernames)
        if product_manager_username and product_manager_username not in selected:
            raise ApiError(422, "The product manager must be selected as a team member")
        with self.table.transaction():
            for person in self.users():
                profile = self._person_profile(person["username"]) or {}
                team_ids = set(profile.get("team_ids", []))
                product_teams = set(profile.get("product_manager_team_ids", []))
                if person["username"] in selected:
                    team_ids.add(team_id)
                else:
                    team_ids.discard(team_id)
                if person["username"] == product_manager_username:
                    product_teams.add(team_id)
                else:
                    product_teams.discard(team_id)
                self._write_person_profile(user, person["username"], person.get("active", True), sorted(team_ids), sorted(product_teams))
        return self.admin_team(user, team_id)

    def _upsert_question_library(self, user: dict[str, Any], text: str, *, source_team_id: str | None = None) -> dict[str, Any]:
        normalized = " ".join(text.lower().split())
        question_id = f"Q-{hashlib.sha1(normalized.encode()).hexdigest()[:12].upper()}"
        current = self.table.get(f"ADMIN#QUESTION#{question_id}", "STATE") or {}
        sources = set(current.get("source_team_ids", []))
        if source_team_id:
            sources.add(source_team_id)
        item = {
            "PK": f"ADMIN#QUESTION#{question_id}", "SK": "STATE", "entity_type": "ADMIN_QUESTION",
            "question_id": question_id, "text": text.strip(),
            "source_sheets": current.get("source_sheets", []), "source_team_ids": sorted(sources),
            "created_at": current.get("created_at") or now_iso(), "created_by": current.get("created_by") or user["user_id"],
            "updated_at": now_iso(), "updated_by": user["user_id"],
        }
        self.table.put(item)
        return {"id": question_id, "text": item["text"]}

    def add_admin_question(self, user: dict[str, Any], text: str) -> dict[str, Any]:
        self.require_role(user, "administrator")
        return self._upsert_question_library(user, text)

    def admin_trigger_mapping(self, user: dict[str, Any]) -> dict[str, Any]:
        self.require_role(user, "administrator")
        self._ensure_admin_reference_data()
        mapping_rows = self.table.find(entity_type="ADMIN_TRIGGER_MAPPING")
        mappings: dict[str, list[str]] = {}
        for item in mapping_rows:
            mappings.setdefault(item["team_id"], []).append(item["question_id"])
        questions = [{"id": item["question_id"], "text": item["text"]} for item in self.table.find(entity_type="ADMIN_QUESTION")]
        marker = self.table.get("CONFIG#ADMIN_TRIGGER_MAPPING", "IMPORT") or {}
        return {
            "teams": self.admin_teams(user),
            "questions": sorted(questions, key=lambda item: item["text"].lower()),
            "mappings": {key: sorted(values) for key, values in mappings.items()},
            "source": marker.get("source"), "importedAt": marker.get("imported_at"),
        }

    def update_admin_trigger_mapping(self, user: dict[str, Any], team_id: str, question_ids: list[str]) -> dict[str, Any]:
        self.require_role(user, "administrator")
        self._admin_team_or_404(team_id)
        valid = {item["question_id"] for item in self.table.find(entity_type="ADMIN_QUESTION")}
        unknown = set(question_ids) - valid
        if unknown:
            raise ApiError(422, "The mapping contains an unknown question")
        with self.table.transaction():
            for item in self.table.find(entity_type="ADMIN_TRIGGER_MAPPING", team_id=team_id):
                self.table.delete(item["PK"], item["SK"])
            for question_id in question_ids:
                self.table.put({
                    "PK": "ADMIN#TRIGGER_MAPPING", "SK": f"{team_id}#{question_id}",
                    "entity_type": "ADMIN_TRIGGER_MAPPING", "team_id": team_id, "question_id": question_id,
                    "updated_at": now_iso(), "updated_by": user["user_id"],
                })
        return {"teamId": team_id, "questionIds": question_ids, "updatedAt": now_iso()}

    def admin_policies(self, user: dict[str, Any], team_id: str) -> list[dict[str, Any]]:
        self.require_role(user, "administrator")
        self._admin_team_or_404(team_id)
        return sorted(({
            "id": item["policy_id"], "title": item["title"], "url": item["url"],
            "createdAt": item.get("created_at"), "updatedAt": item.get("updated_at"),
        } for item in self.table.find(entity_type="ADMIN_POLICY", team_id=team_id)), key=lambda item: item["title"].lower())

    def save_admin_policy(self, user: dict[str, Any], team_id: str, title: str, url: str, policy_id: str | None = None) -> dict[str, Any]:
        self.require_role(user, "administrator")
        self._admin_team_or_404(team_id)
        identifier = policy_id or f"POL-{uuid.uuid4()}"
        current = self.table.get(f"ADMIN#POLICY#{identifier}", "STATE") or {}
        if current and current.get("team_id") != team_id:
            raise ApiError(404, "Policy not found for this team")
        item = {
            "PK": f"ADMIN#POLICY#{identifier}", "SK": "STATE", "entity_type": "ADMIN_POLICY",
            "policy_id": identifier, "team_id": team_id, "title": title.strip(), "url": url,
            "created_at": current.get("created_at") or now_iso(), "created_by": current.get("created_by") or user["user_id"],
            "updated_at": now_iso(), "updated_by": user["user_id"],
        }
        self.table.put(item)
        return {"id": identifier, "title": item["title"], "url": item["url"], "createdAt": item["created_at"], "updatedAt": item["updated_at"]}

    def delete_admin_policy(self, user: dict[str, Any], team_id: str, policy_id: str) -> None:
        self.require_role(user, "administrator")
        current = self.table.get(f"ADMIN#POLICY#{policy_id}", "STATE")
        if not current or current.get("team_id") != team_id:
            raise ApiError(404, "Policy not found for this team")
        if not self.table.delete(f"ADMIN#POLICY#{policy_id}", "STATE"):
            raise ApiError(404, "Policy not found")

    def user_by_username(self, username: str) -> dict[str, Any] | None:
        # Normalize here, not just at the HTTP edge. schemas.py's LoginInput
        # lowercases the username for requests that arrive over HTTP, but
        # every in-process caller (tests, seeding, verify_native_runtime.py)
        # reaches this directly with whatever casing it holds -- and accounts
        # are now stored under real names ("carol haupt"), so a caller
        # passing "Carol Haupt" would silently miss. Normalizing at the
        # service boundary makes lookup case-insensitive for BOTH paths.
        user = self.table.get(f"USERNAME#{login_username(username)}", "PROFILE")
        return self.expand_user(user) if user else None

    def user_by_id(self, user_id: str) -> dict[str, Any] | None:
        return next((user for user in self.users() if user["user_id"] == user_id), None)

    def login(self, username: str, password: str) -> tuple[str, dict[str, Any], str]:
        user = self.user_by_username(username)
        # The salt must be the NORMALIZED username, matching how the stored
        # hash was seeded (seeded_password_hash) -- otherwise the same
        # credentials verify over HTTP (where LoginInput already lowercased)
        # but fail for an in-process caller that passed the name as typed.
        expected = password_hash(login_username(username), password)
        if not user or not hmac.compare_digest(user["password"], expected):
            raise ApiError(401, "Invalid username or password")
        if not user.get("active", True):
            raise ApiError(403, "This account is deactivated")
        token = secrets.token_urlsafe(32)
        # Overridable, because the right answer differs by deployment and the
        # default was quietly wrong for this one. Eight hours on a localhost
        # demo box meant signing in the evening before a walkthrough and
        # finding the session dead in the morning — a security-shaped number
        # protecting nothing, expiring exactly where it costs the most.
        expires_at = (
            datetime.now(UTC) + timedelta(hours=_session_hours())
        ).isoformat().replace("+00:00", "Z")
        self.table.put({
            "PK": f"SESSION#{token_hash(token)}", "SK": "META", "entity_type": "SESSION",
            "user_id": user["user_id"], "created_at": now_iso(), "expires_at": expires_at,
        })
        return token, self.public_user(user), expires_at

    def logout(self, token: str | None) -> None:
        if token:
            self.table.delete(f"SESSION#{token_hash(token)}", "META")

    def authenticate(self, token: str | None) -> dict[str, Any]:
        if not token:
            raise ApiError(401, "Authentication required")
        session = self.table.get(f"SESSION#{token_hash(token)}", "META")
        if not session or parse_iso(session["expires_at"]) <= datetime.now(UTC):
            raise ApiError(401, "Session expired")
        user = self.user_by_id(session["user_id"])
        if not user or not user.get("active", True):
            raise ApiError(401, "Account is unavailable")
        return user

    @staticmethod
    def require_role(user: dict[str, Any], *roles: str) -> None:
        if user["role"] not in roles:
            raise ApiError(403, "You do not have permission for this action")

    @staticmethod
    def effective_lead_user_id(user: dict[str, Any]) -> str:
        """Whose Task Force Lead portfolio this account reads.

        A Task Force Lead reads their own. A Domain Lead reads the lead they
        mirror. One function so every scoping decision -- this service's own
        queries AND the actor id relayed to the consolidated backend/ engine --
        answers the question identically; two independent derivations would be
        free to drift into showing a Domain Lead a different portfolio than the
        lead they are supposed to be shadowing."""
        return DOMAIN_LEAD_MIRRORS.get(user["username"], user["user_id"])

    def audit(self, request_id: str, actor: str, action: str, entity_ref: str, detail: str) -> dict[str, Any]:
        timestamp = now_iso()
        event_id = f"EVT-{uuid.uuid4()}"
        item = {
            "PK": f"REQUEST#{request_id}", "SK": f"AUDIT#{timestamp}#{event_id}", "entity_type": "AUDIT_EVENT",
            "event_id": event_id, "request_id": request_id, "actor_user_id": actor, "action": action,
            "entity_ref": entity_ref, "detail": detail, "timestamp": timestamp,
        }
        try:
            return self.table.put(item, if_absent=True)
        except ConditionalWriteError as error:
            raise ApiError(409, "Audit event collision") from error

    def request(self, request_id: str) -> dict[str, Any]:
        item = self.table.get(f"REQUEST#{request_id}", "META")
        if not item:
            raise ApiError(404, "Request not found")
        return item

    def request_items(self, request_id: str, prefix: str) -> list[dict[str, Any]]:
        return self.table.query(f"REQUEST#{request_id}", begins_with=prefix)

    def packages(self, request_id: str) -> list[dict[str, Any]]:
        return sorted(self.request_items(request_id, "PACKAGE#"), key=lambda row: (row["role"] == "INFORMED", row["team_name"]))

    def access_request(self, user: dict[str, Any], request_id: str) -> None:
        request = self.request(request_id)
        if user["role"] in {"taskforce-lead", "domain-lead"} and request.get("assigned_taskforce_lead_user_id") == self.effective_lead_user_id(user):
            return
        if user["role"] == "decision-owner" and request["status"] in {"DECIDED", "CLOSED"}:
            return
        if user["role"] == "request-owner" and request["submitter_user_id"] == user["user_id"]:
            return
        if user["role"] == "expert-reviewer" and any(package.get("assignee_user_id") == user["user_id"] for package in self.packages(request_id)):
            return
        raise ApiError(403, "Request access denied")

    def active_package(self, user: dict[str, Any], request_id: str) -> dict[str, Any] | None:
        packages = self.packages(request_id)
        if user["role"] == "expert-reviewer":
            return next((package for package in packages if package.get("assignee_user_id") == user["user_id"]), None)
        return next((package for package in packages if package["role"] == "APPROVE" and package["status"] != "DECIDED"), packages[0] if packages else None)

    def snapshot(self, user: dict[str, Any], request_id: str) -> dict[str, Any]:
        self.access_request(user, request_id)
        packages = self.packages(request_id)
        return {
            "request": self.request(request_id),
            "activePackage": self.active_package(user, request_id),
            "packages": packages,
            "answers": self.request_items(request_id, "ANSWER#"),
            "evidence": self.request_items(request_id, "EVIDENCE#"),
            "clarifications": sorted(self.request_items(request_id, "CLAR#"), key=lambda row: row["asked_at"], reverse=True),
            "auditEvents": sorted(self.request_items(request_id, "AUDIT#"), key=lambda row: row["timestamp"], reverse=True)[:80],
        }

    def reviewer_queue(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        self.require_role(user, "expert-reviewer")
        packages = self.table.find(entity_type="TEAM_PACKAGE")
        if user["role"] == "expert-reviewer":
            packages = [package for package in packages if package.get("assignee_user_id") == user["user_id"]]
        items = []
        for package in packages:
            request = self.request(package["request_id"])
            open_clarifications = len([item for item in self.request_items(package["request_id"], "CLAR#") if item["package_id"] == package["package_id"] and item["status"] == "OPEN"])
            items.append({**package, "title": request["title"], "request_status": request["status"], "request_type": request["request_type"], "risk_tier": request["risk_tier"], "business_unit": request["business_unit"], "overall_due_date": request["overall_due_date"], "open_clarifications": open_clarifications})
        order = {"CLARIFICATION_REQUESTED": 0, "NOTIFIED": 1, "IN_REVIEW": 2, "DECIDED": 3}
        return sorted(items, key=lambda item: (order.get(item["status"], 9), item.get("due_date") or "9999"))

    def start_review(self, user: dict[str, Any], request_id: str) -> dict[str, Any]:
        self.require_role(user, "expert-reviewer")
        request = self.request(request_id)
        if request["status"] == "ON_HOLD":
            raise ApiError(409, "The Task Force Lead request hold pauses every unfinished team workflow")
        if request["status"] == "REMEDIATION_REQUIRED":
            raise ApiError(409, "The rejecting team resumes only after the submitter resubmits remediation")
        if request["status"] in {"CLOSED", "CLOSED_COMPLETE", "CLOSED_INCOMPLETE"}:
            raise ApiError(409, "Closed requests cannot be reviewed")
        package = self.active_package(user, request_id)
        if not package:
            raise ApiError(404, "No assigned review package was found")
        if package["status"] == "NOTIFIED":
            package["status"] = "IN_REVIEW"
            self.table.put(package)
            self.audit(request_id, user["user_id"], "TEAM_REVIEW_STARTED", package["package_id"], f"{user['display_name']} opened the complete team package.")
        return self.snapshot(user, request_id)

    def ask_clarification(self, user: dict[str, Any], request_id: str, question: str) -> dict[str, Any]:
        self.require_role(user, "expert-reviewer")
        request = self.request(request_id)
        if request["status"] == "ON_HOLD":
            raise ApiError(409, "The Task Force Lead request hold pauses every unfinished team workflow")
        if request["status"] in {"CLOSED", "CLOSED_COMPLETE", "CLOSED_INCOMPLETE"}:
            raise ApiError(409, "Closed requests cannot request clarification")
        package = self.active_package(user, request_id)
        if not package or package["role"] != "APPROVE":
            raise ApiError(404, "Decision-bearing package not found")
        if package["status"] == "DECIDED":
            raise ApiError(409, "A decided package cannot request clarification")
        clarification_id = f"CLAR-{uuid.uuid4()}"
        paused_at = now_iso()
        with self.table.transaction():
            self.table.put({
                "PK": f"REQUEST#{request_id}", "SK": f"CLAR#{clarification_id}", "entity_type": "CLARIFICATION",
                "clarification_id": clarification_id, "request_id": request_id, "package_id": package["package_id"],
                "question": question, "status": "OPEN", "asked_by": user["user_id"], "asked_at": paused_at,
                "answer_text": None, "answered_by": None, "answered_at": None,
            }, if_absent=True)
            package["status"] = "CLARIFICATION_REQUESTED"
            package["clock_state"] = "PAUSED"
            package["pause_started_at"] = paused_at
            self.table.put(package)
            self.audit(request_id, user["user_id"], "CLARIFICATION_REQUESTED", clarification_id, f"{package['team_name']} asked: {question}")
        return self.snapshot(user, request_id)

    def open_clarifications(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        self.require_role(user, "request-owner")
        requests = self.table.find(entity_type="REQUEST")
        if user["role"] == "request-owner":
            requests = [request for request in requests if request["submitter_user_id"] == user["user_id"]]
        results = []
        for request in requests:
            packages = {package["package_id"]: package for package in self.packages(request["request_id"])}
            for item in self.request_items(request["request_id"], "CLAR#"):
                if item["status"] == "OPEN":
                    package = packages[item["package_id"]]
                    results.append({**item, "title": request["title"], "team_name": package["team_name"], "clock_state": package["clock_state"]})
        return sorted(results, key=lambda item: item["asked_at"])

    def submitter_requests(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        self.require_role(user, "request-owner")
        requests = self.table.find(entity_type="REQUEST")
        if user["role"] == "request-owner":
            requests = [request for request in requests if request["submitter_user_id"] == user["user_id"]]
        results = []
        for request in requests:
            packages = self.packages(request["request_id"])
            clarifications = self.request_items(request["request_id"], "CLAR#")
            decision_packages = [package for package in packages if package["role"] == "APPROVE"]
            results.append({
                "requestId": request["request_id"], "title": request["title"],
                "requestType": request["request_type"], "businessUnit": request["business_unit"],
                "riskTier": request["risk_tier"], "status": request["status"],
                "submittedAt": request["submitted_at"], "overallDueAt": request.get("overall_due_date"),
                "teamCount": len(packages),
                "decisionTeams": len(decision_packages),
                "completedTeams": sum(1 for package in decision_packages if package["status"] == "DECIDED"),
                "openClarifications": sum(1 for item in clarifications if item["status"] == "OPEN"),
                "finalDecision": request.get("final_decision"),
                "teams": [
                    {"id": package["team_id"], "name": package["team_name"], "role": package["role"], "status": package["status"], "clockState": package["clock_state"], "dueAt": package.get("due_date")}
                    for package in packages
                ],
            })
        return sorted(results, key=lambda item: item["submittedAt"], reverse=True)

    def answer_clarification(self, user: dict[str, Any], clarification_id: str, answer: str) -> dict[str, Any]:
        self.require_role(user, "request-owner")
        clarification = next((item for item in self.table.find(entity_type="CLARIFICATION") if item["clarification_id"] == clarification_id), None)
        if not clarification:
            raise ApiError(404, "Clarification not found")
        self.access_request(user, clarification["request_id"])
        if clarification["status"] != "OPEN":
            raise ApiError(409, "Clarification is already resolved")
        package = next(package for package in self.packages(clarification["request_id"]) if package["package_id"] == clarification["package_id"])
        request = self.request(clarification["request_id"])
        if request["status"] in {"CLOSED", "CLOSED_COMPLETE", "CLOSED_INCOMPLETE"}:
            raise ApiError(409, "Closed requests cannot accept clarification responses")
        with self.table.transaction():
            clarification.update({"status": "RESOLVED", "answer_text": answer, "answered_by": user["user_id"], "answered_at": now_iso()})
            self.table.put(clarification)
            remaining = [item for item in self.request_items(clarification["request_id"], "CLAR#") if item["package_id"] == package["package_id"] and item["status"] == "OPEN"]
            if not remaining:
                resumed_at = now_iso()
                pause_started_at = package.get("pause_started_at")
                paused_days = business_days_between(pause_started_at, resumed_at) if pause_started_at else 0
                if package.get("due_date") and paused_days:
                    package["due_date"] = add_business_days(package["due_date"], paused_days)
                package["pause_started_at"] = None
                if request["status"] == "ON_HOLD":
                    active_hold = next((item for item in self.request_items(clarification["request_id"], "HOLD#") if item.get("active")), None)
                    if active_hold:
                        for prior_state in active_hold.get("package_states", []):
                            if prior_state["package_id"] == package["package_id"]:
                                prior_state.update({"status": "IN_REVIEW", "clock_state": "RUNNING"})
                                self.table.put(active_hold)
                                break
                    detail = f"{user['display_name']} answered the clarification; the team remains paused by the request-level hold."
                else:
                    package["status"] = "IN_REVIEW"
                    package["clock_state"] = "RUNNING"
                    self.table.put(package)
                    detail = f"{user['display_name']} answered the clarification; the team clock resumed."
            else:
                detail = f"{user['display_name']} answered the clarification; another team question remains open."
            self.audit(clarification["request_id"], user["user_id"], "CLARIFICATION_RESOLVED", clarification_id, detail)
        return self.snapshot(user, clarification["request_id"])

    def decide(self, user: dict[str, Any], request_id: str, decision: str, rationale: str) -> dict[str, Any]:
        self.require_role(user, "expert-reviewer")
        request = self.request(request_id)
        if request["status"] == "ON_HOLD":
            raise ApiError(409, "The Task Force Lead request hold pauses every unfinished team workflow")
        if request["status"] == "REMEDIATION_REQUIRED":
            raise ApiError(409, "The rejecting team resumes only after the submitter resubmits remediation")
        if request["status"] in {"CLOSED", "CLOSED_COMPLETE", "CLOSED_INCOMPLETE"}:
            raise ApiError(409, "Closed requests cannot receive team decisions")
        package = self.active_package(user, request_id)
        if not package or package["role"] != "APPROVE":
            raise ApiError(404, "Decision-bearing package not found")
        if package["status"] == "DECIDED":
            raise ApiError(409, "This team decision is immutable; submit a new request to change the outcome")
        open_items = [item for item in self.request_items(request_id, "CLAR#") if item["package_id"] == package["package_id"] and item["status"] == "OPEN"]
        if open_items:
            raise ApiError(409, "Resolve open clarification before deciding")
        with self.table.transaction():
            decided_at = now_iso()
            if decision == "REJECTED":
                package["rejection_count"] = int(package.get("rejection_count", 0)) + 1
                package["last_rejection_reason"] = rationale
                package.update({
                    "status": "REMEDIATION_REQUIRED", "clock_state": "PAUSED",
                    "pause_started_at": decided_at, "decision": "REJECTED",
                    "decided_by": user["user_id"], "decided_at": decided_at, "rationale": rationale,
                })
                attempt_id = f"ATTEMPT-{uuid.uuid4()}"
                self.table.put({
                    "PK": f"REQUEST#{request_id}",
                    "SK": f"TEAM_DECISION_ATTEMPT#{decided_at}#{attempt_id}",
                    "entity_type": "TEAM_DECISION_ATTEMPT", "attempt_id": attempt_id,
                    "request_id": request_id, "package_id": package["package_id"],
                    "team_id": package["team_id"], "team_name": package["team_name"],
                    "decision": "REJECTED", "rationale": rationale,
                    "decided_by": user["user_id"], "decided_at": decided_at,
                    "rejection_number": package["rejection_count"],
                })
                request.update({
                    "status": "REMEDIATION_REQUIRED", "holding_point": "Submitter",
                    "holding_since": decided_at, "last_activity_at": decided_at,
                    "version": request["version"] + 1,
                })
                self.table.put(package)
                self.table.put(request)
                self.audit(request_id, user["user_id"], "TEAM_REJECTION_RECORDED", package["package_id"], f"{package['team_name']} rejected the submission and returned it for remediation. The same team clock is paused with its remaining balance.")
                submitter_notice_id = f"NTF-{uuid.uuid4()}"
                self.table.put({
                    "PK": f"REQUEST#{request_id}", "SK": f"NOTIFICATION#{decided_at}#{submitter_notice_id}",
                    "entity_type": "NOTIFICATION", "notification_id": submitter_notice_id,
                    "request_id": request_id, "recipient": request["submitter_user_id"],
                    "notification_type": "REMEDIATION_REQUIRED", "channel": "IN_APP_AND_LINK_EMAIL",
                    "message": f"{package['team_name']} returned {request['title']} for remediation: {rationale}",
                    "sent_at": decided_at,
                })
            else:
                package.update({
                    "status": "DECIDED", "clock_state": "STOPPED", "pause_started_at": None,
                    "decision": decision, "decided_by": user["user_id"],
                    "decided_at": decided_at, "rationale": rationale,
                })
                self.table.put(package)
                self.audit(request_id, user["user_id"], "TEAM_DECISION_RECORDED", package["package_id"], f"{package['team_name']} recorded {decision}; decision is immutable.")

            if decision == "REJECTED" and package["rejection_count"] >= int(request.get("rejection_alert_threshold", 2)):
                notification_id = f"NTF-{uuid.uuid4()}"
                self.table.put({
                    "PK": f"REQUEST#{request_id}", "SK": f"NOTIFICATION#{decided_at}#{notification_id}",
                    "entity_type": "NOTIFICATION", "notification_id": notification_id,
                    "request_id": request_id, "recipient": request.get("assigned_taskforce_group_id"),
                    "notification_type": "REPEAT_REJECTION_ALERT", "channel": "IN_APP_AND_LINK_EMAIL",
                    "message": f"{package['team_name']} recorded rejection #{package['rejection_count']}. Reason: {rationale}",
                    "sent_at": decided_at,
                })
                self.audit(request_id, "SYSTEM", "REPEAT_REJECTION_ALERT", package["package_id"], f"Task Force Lead notified after {package['team_name']} rejection #{package['rejection_count']}; no automatic closure was applied.")
            remaining = [item for item in self.packages(request_id) if item["role"] == "APPROVE" and (item["status"] != "DECIDED" or item.get("decision") == "REJECTED")]
            if decision != "REJECTED" and not remaining:
                request["status"] = "DECIDED"
                request["version"] += 1
                self.table.put(request)
                self.audit(request_id, "SYSTEM", "REQUEST_DECIDED", request_id, "Every activated decision-bearing team recorded an outcome.")
        return self.snapshot(user, request_id)

    def resubmit_after_rejection(self, user: dict[str, Any], request_id: str, response: str) -> dict[str, Any]:
        self.require_role(user, "request-owner")
        request = self.request(request_id)
        self.access_request(user, request_id)
        if request["status"] != "REMEDIATION_REQUIRED":
            raise ApiError(409, "This request is not awaiting remediation")
        rejected = [package for package in self.packages(request_id) if package["status"] == "REMEDIATION_REQUIRED" and package.get("decision") == "REJECTED"]
        if not rejected:
            raise ApiError(409, "No rejecting governance team is awaiting resubmission")
        resumed_at = now_iso()
        remediation_id = f"REM-{uuid.uuid4()}"
        with self.table.transaction():
            for package in rejected:
                pause_started_at = package.get("pause_started_at")
                paused_days = business_days_between(pause_started_at, resumed_at) if pause_started_at else 0
                if package.get("due_date") and paused_days:
                    package["due_date"] = add_business_days(package["due_date"], paused_days)
                package.update({
                    "status": "IN_REVIEW", "clock_state": "RUNNING", "pause_started_at": None,
                    "decision": None, "decided_by": None, "decided_at": None, "rationale": None,
                    "last_remediation_id": remediation_id, "last_remediation_at": resumed_at,
                })
                self.table.put(package)
                notification_id = f"NTF-{uuid.uuid4()}"
                self.table.put({
                    "PK": f"REQUEST#{request_id}", "SK": f"NOTIFICATION#{resumed_at}#{notification_id}",
                    "entity_type": "NOTIFICATION", "notification_id": notification_id,
                    "request_id": request_id, "recipient": package["team_id"],
                    "notification_type": "REMEDIATION_RESUBMITTED", "channel": "IN_APP_AND_LINK_EMAIL",
                    "message": f"{request['title']} was resubmitted for {package['team_name']} re-review. The existing team clock resumed with its remaining balance.",
                    "sent_at": resumed_at,
                })
            self.table.put({
                "PK": f"REQUEST#{request_id}", "SK": f"REMEDIATION#{resumed_at}#{remediation_id}",
                "entity_type": "REMEDIATION", "remediation_id": remediation_id,
                "request_id": request_id, "response": response,
                "submitted_by": user["user_id"], "submitted_at": resumed_at,
                "team_ids": [package["team_id"] for package in rejected],
            })
            request.update({
                "status": "IN_REVIEW", "holding_point": rejected[0]["team_name"],
                "holding_since": resumed_at, "last_activity_at": resumed_at,
                "version": request["version"] + 1,
            })
            self.table.put(request)
            self.audit(request_id, user["user_id"], "REMEDIATION_RESUBMITTED", remediation_id, f"Submitter resubmitted remediation to {', '.join(package['team_name'] for package in rejected)}. Prior approvals remain final; only rejecting teams resumed review.")
        return self.snapshot(user, request_id)

    def decision_queue(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        self.require_role(user, "decision-owner")
        return sorted([request for request in self.table.find(entity_type="REQUEST") if request["status"] == "DECIDED" and not request.get("final_decision")], key=lambda item: item["submitted_at"])

    def final_decision(self, user: dict[str, Any], request_id: str, decision: str, rationale: str) -> dict[str, Any]:
        self.require_role(user, "decision-owner")
        request = self.request(request_id)
        if request["status"] != "DECIDED":
            raise ApiError(409, "All decision-bearing teams must decide first")
        if request.get("final_decision"):
            raise ApiError(409, "Final decision is immutable")
        request.update({
            "status": "CLOSED", "final_decision": decision, "final_decided_by": user["user_id"],
            "final_decided_at": now_iso(), "final_rationale": rationale, "version": request["version"] + 1,
        })
        self.table.put(request)
        self.audit(request_id, user["user_id"], "FINAL_DECISION_RECORDED", request_id, f"{user['display_name']} recorded final decision: {decision}.")
        return self.snapshot(user, request_id)

    def portfolio(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        self.require_role(user, "taskforce-lead", "domain-lead")
        rows = []
        for request in self.table.find(entity_type="REQUEST"):
            packages = self.packages(request["request_id"])
            rows.append({
                **request,
                "teams": len(packages),
                "pending": len([package for package in packages if package["role"] == "APPROVE" and package["status"] != "DECIDED"]),
                "paused": len([package for package in packages if package["clock_state"] == "PAUSED"]),
            })
        return rows

    def assistant(self, user: dict[str, Any], request_id: str, message: str) -> str:
        self.require_role(user, "expert-reviewer")
        snapshot = self.snapshot(user, request_id)
        normalized = message.lower()
        package = snapshot["activePackage"]
        if any(word in normalized for word in ("clarif", "block", "missing")):
            open_items = [item for item in snapshot["clarifications"] if item["status"] == "OPEN"]
            reply = f"{len(open_items)} clarification is open. The {package['team_name']} clock is paused until the submitter answers." if open_items else "No clarification is open. The package can proceed to a team decision."
        elif any(word in normalized for word in ("evidence", "document", "provenance")):
            verified = len([item for item in snapshot["evidence"] if item["status"] == "VERIFIED"])
            reply = f"{verified} evidence items are verified. Every answer includes source, relevance score, confirmer, and confirmation time."
        elif any(word in normalized for word in ("sla", "clock", "due")):
            due = parse_iso(package["due_date"]).strftime("%b %d, %Y").replace(" 0", " ") if package.get("due_date") else "no team SLA"
            reply = f"{package['team_name']} is {package['clock_state'].lower()} with a due date of {due}. Clarification pauses only this team clock."
        elif any(word in normalized for word in ("route", "team")):
            approvals = len([item for item in snapshot["packages"] if item["role"] == "APPROVE"])
            reply = f"{len(snapshot['packages'])} complete packages were dispatched together: {approvals} decision-bearing and {len(snapshot['packages']) - approvals} informed. Routing came from versioned criteria, never a model guess."
        elif any(word in normalized for word in ("decid", "approve", "recommend")):
            reply = "I can summarize evidence and identify open controls, but I cannot recommend or record the team's decision. The accountable reviewer must choose and provide rationale."
        else:
            reply = f"{snapshot['request']['title']} is {snapshot['request']['status'].lower().replace('_', ' ')}. Your {package['team_name']} package is {package['status'].lower().replace('_', ' ')}. Ask about evidence, provenance, routing, the SLA clock, or clarification."
        self.audit(request_id, user["user_id"], "REVIEW_GUIDE_QUERY", package["package_id"], "Reviewer used the read-only review guide.")
        return reply

    def role_assistant_context(self, user: dict[str, Any]) -> dict[str, Any]:
        """Describe the database scope available to the signed-in persona."""
        role = user["role"]
        if role == "request-owner":
            requests = self.submitter_requests(user)
            open_clarifications = sum(item["openClarifications"] for item in requests)
            return {
                "label": "GovAI",
                "scope": "Only your submitted requests and questions awaiting your response",
                "introduction": f"I can see {len(requests)} request(s) you submitted and {open_clarifications} open clarification(s).",
                "suggestions": [
                    "Where is my request right now, and who is it waiting on?",
                    "Is anything waiting on me across my requests?",
                    "When will my request be done?",
                ],
            }
        if role == "expert-reviewer":
            queue = self.reviewer_queue(user)
            open_items = [item for item in queue if item["status"] != "DECIDED"]
            return {
                "label": "GovAI",
                "scope": f"Only packages assigned to {user['team']}",
                "introduction": f"I can see {len(open_items)} open review package(s) assigned to you.",
                "suggestions": [
                    "What is due for my team this week, and what is already overdue?",
                    "For each open request in our queue, how much of our SLA have we used?",
                    "Last month, how much time did requests spend with our team versus waiting on submitters?",
                ],
            }
        if role == "decision-owner":
            decisions = self.decision_queue(user)
            return {
                "label": "GovAI",
                "scope": "Only requests ready for your accountable final decision",
                "introduction": f"I can see {len(decisions)} request(s) ready for a final decision.",
                "suggestions": ["What is ready for decision?", "Summarize decision risk", "Which request is due next?"],
            }
        if role == "administrator":
            active_users = self.users()
            reporting_count = len(self.demo_reporting.requests()) if self.demo_reporting.available else 0
            return {
                "label": "GovAI",
                "scope": "Users, role assignments, routing configuration, and system-wide record counts",
                "introduction": f"I can see {len(active_users)} active user accounts and {reporting_count} reporting records in your governed scope.",
                "suggestions": [
                    "Create a bar graph report of open inventory by aging bucket.",
                    "Create a line graph report of average completion time by holder and month.",
                    "Create a bar graph report of submissions versus closures by month.",
                ],
            }
        raise ApiError(403, "No assistant context is assigned to this persona")

    @staticmethod
    def _submitter_holder(item: dict[str, Any]) -> str:
        if item.get("openClarifications"):
            return "You (submitter)"
        if item.get("status") == "ON_HOLD":
            return "Task Force Lead"
        pending = [team for team in item.get("teams", []) if team.get("role") == "APPROVE" and team.get("status") != "DECIDED"]
        if any(team.get("status") in {"CLARIFICATION_REQUESTED", "REMEDIATION_REQUIRED"} for team in pending):
            return "You (submitter)"
        if pending:
            return pending[0]["name"]
        if item.get("status") == "DECIDED":
            return "Final decision owner"
        return "Complete"

    def _submitter_report(self, user: dict[str, Any], normalized: str) -> dict[str, Any]:
        requests = self.submitter_requests(user)
        rows = []
        for item in requests:
            holder = self._submitter_holder(item)
            progress = round(item["completedTeams"] / max(1, item["decisionTeams"]) * 100)
            remaining = days_until(item.get("overallDueAt"))
            rows.append({
                "request": item["title"], "requestId": item["requestId"], "status": item["status"].replace("_", " ").title(),
                "holder": holder, "progress": progress, "due": item.get("overallDueAt"),
                "daysRemaining": remaining, "openQuestions": item["openClarifications"],
            })
        scope = "submitted_by_authenticated_user"
        columns = [
            {"key": "request", "label": "Request"}, {"key": "status", "label": "State"},
            {"key": "holder", "label": "Current holder"}, {"key": "progress", "label": "Approved", "format": "percent"},
            {"key": "due", "label": "Request due", "format": "date"},
        ]
        if any(phrase in normalized for phrase in ("waiting on me", "my response", "needs my", "action")):
            waiting = [row for row in rows if row["holder"] == "You (submitter)"]
            return build_report_artifact(
                report_type="submitter_actions", chart_type="donut", title="Work waiting on you",
                subtitle="Open requests split by whether the next action belongs to you",
                metric="requests_by_current_holder", scope=scope,
                data=[{"label": "Waiting on you", "value": len(waiting)}, {"label": "Moving elsewhere", "value": len(rows) - len(waiting)}],
                kpis=[{"label": "Needs your response", "value": len(waiting), "tone": "warning"}, {"label": "Open questions", "value": sum(row["openQuestions"] for row in rows)}, {"label": "Total requests", "value": len(rows)}],
                columns=columns, rows=waiting or rows,
                insight="No action is hidden: the detail table identifies the current holder for every request.",
            )
        if any(phrase in normalized for phrase in ("when", "done", "finish", "due", "complete")):
            dated = [row for row in rows if row["daysRemaining"] is not None]
            return build_report_artifact(
                report_type="submitter_completion_forecast", chart_type="timeline", title="Request completion outlook",
                subtitle="Request-level promise dates and remaining approval progress",
                metric="request_due_date_and_progress", scope=scope,
                data=[{"label": row["request"], "value": max(0, row["daysRemaining"] or 0), "unit": "d", "meta": row["holder"], "progress": row["progress"]} for row in dated],
                kpis=[{"label": "Due next", "value": min((row["daysRemaining"] for row in dated), default=0), "unit": " days"}, {"label": "Average approved", "value": round(sum(row["progress"] for row in rows) / max(1, len(rows))), "unit": "%"}],
                columns=columns, rows=rows,
                insight="Dates are request-level targets; paused work stays visible with its current holder.",
            )
        holder_counts: dict[str, int] = {}
        for row in rows:
            holder_counts[row["holder"]] = holder_counts.get(row["holder"], 0) + 1
        return build_report_artifact(
            report_type="submitter_request_position", chart_type="progress", title="Where your requests are now",
            subtitle="Live approval progress and the person or team holding the next action",
            metric="request_progress_and_holder", scope=scope,
            data=[{"label": row["request"], "value": row["progress"], "unit": "%", "meta": row["holder"], "status": row["status"]} for row in rows],
            kpis=[{"label": "Active requests", "value": sum(row["status"] not in {"Closed", "Closed Complete", "Closed Incomplete"} for row in rows)}, {"label": "Current holders", "value": len(holder_counts)}, {"label": "Waiting on you", "value": holder_counts.get("You (submitter)", 0), "tone": "warning"}],
            columns=columns, rows=rows,
            insight="Each progress bar is paired with the live current holder, so status and ownership are read together.",
        )

    def _reviewer_report(self, user: dict[str, Any], normalized: str) -> dict[str, Any]:
        queue = self.reviewer_queue(user)
        open_items = [item for item in queue if item["status"] != "DECIDED"]
        now = datetime.now(UTC)
        rows = []
        for item in open_items:
            due_in = days_until(item.get("due_date"), now=now)
            start = item.get("queue_entered_at") or item.get("clock_started_at")
            end = item.get("pause_started_at") or now
            elapsed = max(0, business_days_between(start, end)) if start else 0
            allowed = int(item.get("sla_days") or max(1, business_days_between(start, item["due_date"]))) if start and item.get("due_date") else max(1, elapsed)
            clarification_days = 0
            for clarification in self.request_items(item["request_id"], "CLAR#"):
                if clarification.get("package_id") == item["package_id"]:
                    clarification_days += max(0, business_days_between(clarification["asked_at"], clarification.get("answered_at") or now))
            rows.append({
                "request": item["title"], "requestId": item["request_id"], "state": item["status"].replace("_", " ").title(),
                "due": item.get("due_date"), "daysToDue": due_in, "slaUsed": min(160, round(elapsed / max(1, allowed) * 100)),
                "teamDays": max(0, elapsed - clarification_days), "submitterDays": clarification_days,
                "holder": "Submitter" if str(item.get("clock_state", "")).startswith("PAUSED") else user["team"],
            })
        scope = f"assigned_team:{user['team']}"
        columns = [
            {"key": "request", "label": "Request"}, {"key": "state", "label": "State"},
            {"key": "holder", "label": "Current holder"}, {"key": "due", "label": "Team due", "format": "date"},
            {"key": "slaUsed", "label": "SLA used", "format": "percent"},
        ]
        if any(phrase in normalized for phrase in ("last month", "versus waiting", "time did", "held time")):
            return build_report_artifact(
                report_type="reviewer_holder_time", chart_type="stacked-bar", title="Team time versus submitter wait",
                subtitle="Business days attributed from each assigned package’s clock and clarification pauses",
                metric="business_days_by_holder", scope=scope,
                data=[{"label": row["request"], "value": row["teamDays"] + row["submitterDays"]} for row in rows],
                series=[
                    {"name": "With your team", "data": [{"label": row["request"], "value": row["teamDays"]} for row in rows]},
                    {"name": "Waiting on submitter", "data": [{"label": row["request"], "value": row["submitterDays"]} for row in rows]},
                ],
                kpis=[{"label": "Team-held days", "value": sum(row["teamDays"] for row in rows), "unit": "d"}, {"label": "Submitter wait", "value": sum(row["submitterDays"] for row in rows), "unit": "d"}],
                columns=columns + [{"key": "teamDays", "label": "Team days"}, {"key": "submitterDays", "label": "Submitter days"}], rows=rows,
                insight="Holder time is separated between your team and submitter clarification waits, so paused days are not charged to the team’s accountable SLA.",
            )
        if "sla" in normalized or "clock" in normalized or "used" in normalized:
            return build_report_artifact(
                report_type="reviewer_sla_utilization", chart_type="progress", title="SLA consumed by open request",
                subtitle="Percent of each assigned team allowance already used",
                metric="team_sla_utilization_percent", scope=scope,
                data=[{"label": row["request"], "value": row["slaUsed"], "unit": "%", "meta": row["holder"], "status": "Overdue" if (row["daysToDue"] or 0) < 0 else row["state"]} for row in rows],
                kpis=[{"label": "Open packages", "value": len(rows)}, {"label": "At or over 80%", "value": sum(row["slaUsed"] >= 80 for row in rows), "tone": "warning"}, {"label": "Overdue", "value": sum((row["daysToDue"] or 0) < 0 for row in rows), "tone": "danger"}],
                columns=columns, rows=rows,
                insight="Submitter pause time is excluded from SLA utilization and remains visible in the holder column.",
            )
        overdue = [row for row in rows if row["daysToDue"] is not None and row["daysToDue"] < 0]
        due_week = [row for row in rows if row["daysToDue"] is not None and 0 <= row["daysToDue"] <= 7]
        return build_report_artifact(
            report_type="reviewer_due_work", chart_type="deadline", title="Due this week and overdue",
            subtitle="Your team’s open queue ordered around the current SLA deadline",
            metric="assigned_packages_by_due_position", scope=scope,
            data=[{"label": row["request"], "value": abs(row["daysToDue"] or 0), "unit": "d", "meta": "overdue" if (row["daysToDue"] or 0) < 0 else "remaining", "status": row["holder"]} for row in overdue + due_week],
            kpis=[{"label": "Due this week", "value": len(due_week), "tone": "warning"}, {"label": "Already overdue", "value": len(overdue), "tone": "danger"}, {"label": "Paused with submitter", "value": sum(row["holder"] == "Submitter" for row in rows)}],
            columns=columns, rows=overdue + due_week if overdue or due_week else rows,
            insight="The current holder stays attached to every deadline; overdue running clocks and paused submitter waits are deliberately reported separately.",
        )

    def _admin_report(self, normalized: str) -> dict[str, Any]:
        if self.demo_reporting.available:
            supplied = self.demo_reporting.admin_artifact(normalized)
            if supplied:
                return supplied
        requests = self.table.find(entity_type="REQUEST")
        packages = self.table.find(entity_type="TEAM_PACKAGE")
        now = datetime.now(UTC)
        scope = "system_wide_governance_records"
        open_requests = [item for item in requests if item["status"] not in CLOSED_STATUSES]
        if "completion time" in normalized or "held the time" in normalized or "trending this year" in normalized:
            months: dict[str, dict[str, list[int]]] = {}
            table_rows = []
            for item in requests:
                month = month_label(item.get("closed_at") or item["submitted_at"])
                buckets = months.setdefault(month, {"Submitters": [], "Governance teams": [], "Task Force Lead": []})
                total = days_between(item["submitted_at"], now=parse_iso(item.get("closed_at") or now_iso()))
                holder_days = days_between(item.get("holding_since") or item["submitted_at"], now=parse_iso(item.get("closed_at") or now_iso()))
                holder = str(item.get("holding_point", "Governance teams"))
                category = "Submitters" if "submitter" in holder.lower() else "Task Force Lead" if "task force" in holder.lower() else "Governance teams"
                buckets[category].append(holder_days)
                if category != "Governance teams":
                    buckets["Governance teams"].append(max(0, total - holder_days))
                table_rows.append({"request": item["title"], "month": month, "totalDays": total, "currentHolder": holder, "holderDays": holder_days})
            labels = list(months)
            series = [{"name": name, "data": [{"label": label, "value": round(sum(months[label][name]) / max(1, len(months[label][name])))} for label in labels]} for name in ("Submitters", "Governance teams", "Task Force Lead")]
            return build_report_artifact(
                report_type="admin_completion_attribution", chart_type="multi-line", title="Average completion time by holder",
                subtitle="Calendar-day trend split by recorded time owner",
                metric="average_days_by_holder_and_month", scope=scope, series=series,
                kpis=[{"label": "Requests measured", "value": len(requests)}, {"label": "Average total days", "value": round(sum(row["totalDays"] for row in table_rows) / max(1, len(table_rows))), "unit": "d"}, {"label": "Holder categories", "value": 3}],
                columns=[{"key": "request", "label": "Request"}, {"key": "month", "label": "Month"}, {"key": "totalDays", "label": "Total days"}, {"key": "currentHolder", "label": "Recorded holder"}, {"key": "holderDays", "label": "Holder days"}], rows=table_rows,
                insight="Holder attribution uses recorded holding intervals; it does not charge paused time to a governance team.",
            )
        if "submissions" in normalized or "closures" in normalized or "meeting their sla" in normalized:
            monthly: dict[str, dict[str, int]] = {}
            for item in requests:
                submitted = month_label(item["submitted_at"])
                monthly.setdefault(submitted, {"submitted": 0, "closed": 0})["submitted"] += 1
                if item.get("closed_at"):
                    closed = month_label(item["closed_at"])
                    monthly.setdefault(closed, {"submitted": 0, "closed": 0})["closed"] += 1
            team_stats: dict[str, dict[str, int]] = {}
            for package in packages:
                if package.get("role") != "APPROVE":
                    continue
                stat = team_stats.setdefault(package["team_name"], {"routes": 0, "within": 0})
                stat["routes"] += 1
                end = package.get("decided_at") or now_iso()
                if not package.get("due_date") or parse_iso(end) <= parse_iso(package["due_date"]):
                    stat["within"] += 1
            labels = list(monthly)
            team_rows = [{"team": team, "routes": stat["routes"], "slaMet": round(stat["within"] / max(1, stat["routes"]) * 100)} for team, stat in sorted(team_stats.items())]
            return build_report_artifact(
                report_type="admin_flow_and_sla", chart_type="grouped-bar", title="Submissions, closures, and team SLA",
                subtitle="Monthly demand versus throughput, with accountable team performance below",
                metric="monthly_submissions_closures_and_team_sla", scope=scope,
                series=[{"name": "Submissions", "data": [{"label": label, "value": monthly[label]["submitted"]} for label in labels]}, {"name": "Closures", "data": [{"label": label, "value": monthly[label]["closed"]} for label in labels]}],
                kpis=[{"label": "Submitted", "value": len(requests)}, {"label": "Closed", "value": sum(item["status"] in CLOSED_STATUSES for item in requests)}, {"label": "Teams at 100% SLA", "value": sum(row["slaMet"] == 100 for row in team_rows)}],
                columns=[{"key": "team", "label": "Governance team"}, {"key": "routes", "label": "Routes"}, {"key": "slaMet", "label": "SLA met", "format": "percent"}], rows=team_rows,
                insight="Team SLA is calculated on accountable clock days; paused submitter and Task Force Lead time is excluded.",
            )
        state_counts: dict[str, int] = {}
        bucket_counts = {label: 0 for label in ("0–15 days", "16–30 days", "31–60 days", "61+ days")}
        table_rows = []
        for item in open_requests:
            state = item["status"].replace("_", " ").title()
            age = days_between(item["submitted_at"], now=now)
            bucket = aging_bucket(age)
            state_counts[state] = state_counts.get(state, 0) + 1
            bucket_counts[bucket] += 1
            holder = item.get("holding_point") or next((package["team_name"] for package in self.packages(item["request_id"]) if package.get("role") == "APPROVE" and package.get("status") != "DECIDED"), "Unassigned")
            table_rows.append({"request": item["title"], "state": state, "age": age, "agingBucket": bucket, "holder": holder})
        return build_report_artifact(
            report_type="admin_inventory_aging", chart_type="dashboard", title="Open inventory by state and age",
            subtitle="Current request inventory with aging distribution and holder detail",
            metric="open_requests_by_state_and_aging", scope=scope,
            data=[{"label": label, "value": count} for label, count in state_counts.items()],
            series=[{"name": "Aging", "data": [{"label": label, "value": value} for label, value in bucket_counts.items()]}],
            kpis=[{"label": "Open inventory", "value": len(open_requests)}, {"label": "Over 30 days", "value": sum(row["age"] > 30 for row in table_rows), "tone": "warning"}, {"label": "States", "value": len(state_counts)}],
            columns=[{"key": "request", "label": "Request"}, {"key": "state", "label": "State"}, {"key": "agingBucket", "label": "Aging"}, {"key": "age", "label": "Days open"}, {"key": "holder", "label": "Current holder"}], rows=table_rows,
            insight="The detail table keeps aging and current holder attached to each request instead of reporting totals alone.",
        )

    def _role_report_artifact(self, user: dict[str, Any], normalized: str) -> dict[str, Any]:
        if user["role"] == "request-owner":
            artifact = self._submitter_report(user, normalized)
        elif user["role"] == "expert-reviewer":
            artifact = self._reviewer_report(user, normalized)
        elif user["role"] == "administrator":
            artifact = self._admin_report(normalized)
        else:
            decisions = self.decision_queue(user)
            artifact = build_report_artifact(
                report_type="decision_inventory", chart_type="donut", title="Requests ready for decision",
                subtitle="Accountable final decisions grouped by risk tier",
                metric="decision_ready_by_risk", scope="assigned_final_decisions",
                data=[{"label": risk, "value": sum(item.get("risk_tier") == risk for item in decisions)} for risk in sorted({item.get("risk_tier", "Unset") for item in decisions})],
                kpis=[{"label": "Ready now", "value": len(decisions)}],
                columns=[{"key": "request_id", "label": "Request"}, {"key": "title", "label": "Title"}, {"key": "risk_tier", "label": "Risk"}], rows=decisions,
            )
        return apply_visual_preference(artifact, normalized)

    def role_assistant_response(self, user: dict[str, Any], message: str, history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Answer only from records authorized for the signed-in persona."""
        role = user["role"]
        normalized = message.lower()
        context = self.role_assistant_context(user)
        history = history or []
        report_requested = explicit_report_request(message)

        # The five supplied Administrator reports are prebuilt application
        # charts. Resolve them before Gemini so known demo wording always
        # produces the governed PostgreSQL artifact immediately.
        if role == "administrator" and report_requested and self.demo_reporting.available:
            supplied = self.demo_reporting.admin_artifact(message)
            if supplied:
                return {
                    "reply": f"Built “{supplied['title']}” from the governed PostgreSQL reporting mart.",
                    "context": context,
                    "blocks": [{"type": "chart", "artifact": supplied}],
                    "agentic": False,
                    "deterministic": True,
                    "action": "report",
                }

        if role == "administrator" and self.govai_agent.available and self.demo_reporting.available:
            try:
                decision = self.govai_agent.respond(
                    role=role, message=message, history=history,
                    context=self.demo_reporting.agent_context(role),
                )
                if decision.action == "report":
                    artifact = (
                        self.demo_reporting.artifact_for_spec(
                            decision.report_spec, message, decision.chart_type, role,
                        )
                        if decision.intent == "dynamic_reporting" and decision.report_spec
                        else self.demo_reporting.artifact_for_intent(
                            decision.intent, message, decision.chart_type,
                        )
                    )
                    if not artifact:
                        raise AgenticReportingError("GovAI selected an unavailable report")
                    artifact.setdefault("agentic", {})["model"] = self.govai_agent.model
                    return {
                        "reply": decision.reply, "context": context,
                        "blocks": [{"type": "chart", "artifact": artifact}],
                        "agentic": True, "action": "report",
                    }
                return {
                    "reply": decision.reply, "context": context, "blocks": [],
                    "agentic": True, "action": decision.action,
                }
            except AgenticReportingError as error:
                LOGGER.warning("GovAI admin conversational fallback: %s", error)

        report_pending = report_gate_open(message, history) and not report_requested

        if role == "request-owner":
            requests = self.submitter_requests(user)
            clarification_total = sum(item["openClarifications"] for item in requests)
            if "clarif" in normalized or "response" in normalized or "action" in normalized:
                waiting = [item["title"] for item in requests if item["openClarifications"]]
                reply = f"{clarification_total} clarification(s) need your response" + (f": {', '.join(waiting)}." if waiting else ".")
            elif "due" in normalized:
                dated = [item for item in requests if item.get("overallDueAt")]
                next_item = min(dated, key=lambda item: item["overallDueAt"]) if dated else None
                reply = f"{next_item['title']} has the nearest request-level due date: {next_item['overallDueAt']}." if next_item else "None of your requests has a due date recorded."
            else:
                active = sum(1 for item in requests if item["status"] not in {"CLOSED", "CLOSED_COMPLETE", "CLOSED_INCOMPLETE"})
                reply = f"You have {active} active request(s), {clarification_total} open clarification(s), and {len(requests) - active} closed request(s)."
        elif role == "expert-reviewer":
            queue = self.reviewer_queue(user)
            open_items = [item for item in queue if item["status"] != "DECIDED"]
            paused = [item for item in open_items if str(item.get("clock_state", "")).startswith("PAUSED")]
            overdue = [item for item in open_items if item.get("due_date") and parse_iso(item["due_date"]) < datetime.now(UTC) and not str(item.get("clock_state", "")).startswith("PAUSED")]
            clarifications = sum(item["open_clarifications"] for item in open_items)
            if "clock" in normalized or "sla" in normalized or "overdue" in normalized:
                reply = f"Your assigned queue has {len(overdue)} overdue running team clock(s) and {len(paused)} paused clock(s)."
            elif "clarif" in normalized:
                reply = f"{clarifications} open clarification(s) are attached to your assigned review packages."
            else:
                reply = f"You have {len(open_items)} open review package(s): {len(paused)} paused and {len(overdue)} overdue while running."
        elif role == "decision-owner":
            decisions = self.decision_queue(user)
            if decisions:
                reply = f"{len(decisions)} request(s) are ready for final decision: " + "; ".join(f"{item['request_id']} — {item['title']} ({item['risk_tier']} risk)" for item in decisions[:5]) + "."
            else:
                reply = "No request is currently ready for an accountable final decision."
        elif role == "administrator":
            users = self.users()
            requests = self.table.find(entity_type="REQUEST")
            packages = self.table.find(entity_type="TEAM_PACKAGE")
            configurations = [item for item in self.table.all_items() if str(item.get("entity_type", "")).endswith("CONFIG") or item.get("published")]
            if "role" in normalized or "user" in normalized or "people" in normalized:
                roles: dict[str, int] = {}
                for item in users:
                    roles[item["role"]] = roles.get(item["role"], 0) + 1
                reply = f"{len(users)} active users are assigned one workspace each. Role counts: " + ", ".join(f"{role}: {count}" for role, count in sorted(roles.items())) + "."
            elif "config" in normalized or "publish" in normalized or "routing" in normalized:
                reply = f"{len(configurations)} published or active configuration record(s) are stored in PostgreSQL."
            else:
                active = sum(1 for item in requests if item["status"] not in {"CLOSED", "CLOSED_COMPLETE", "CLOSED_INCOMPLETE"})
                reply = f"The system contains {len(users)} active users, {active} active request(s), and {len(packages)} governance team package(s)."
        else:
            raise ApiError(403, "No assistant context is assigned to this persona")

        if role == "administrator" and not report_requested and not report_pending:
            return {"reply": reply, "context": context, "blocks": [], "agentic": False, "action": "chat"}

        if role == "administrator" and self.demo_reporting.available:
            previous_spec = previous_dynamic_report_spec(history)
            previous_query = previous_report_request(history)
            revision = bool(previous_spec or previous_query) and not report_requested
            rich_interaction = bool(re.search(r"\b(hover|tooltip|drill(?:down)?|breakdown)\b", normalized))
            supplied = None if revision or rich_interaction else self.demo_reporting.admin_artifact(normalized)
            if not supplied:
                planning_message = f"{previous_query}. {message}" if revision and previous_query else message
                dynamic_spec = infer_dynamic_report_spec(planning_message, role, previous_spec)
                if dynamic_spec:
                    artifact = self.demo_reporting.artifact_for_spec(
                        dynamic_spec,
                        message,
                        requested_chart_type(message, history),
                        role,
                    )
                    reply = f"Built “{artifact['title']}” from allow-listed non-confidential PostgreSQL reporting data."
                    return {"reply": reply, "context": context, "blocks": [{"type": "chart", "artifact": artifact}], "agentic": False, "action": "report"}
            if not supplied:
                return {
                    "reply": "What should the report show? I can report on inventory aging, time attribution, monthly flow, team SLA performance, or withdrawn and cancelled outcomes. You can also say ticker pill, pie, bar, or line.",
                    "context": context, "blocks": [], "agentic": False, "action": "clarify",
                }
            artifact = supplied
            reply = f"Built “{artifact['title']}” from the governed PostgreSQL reporting mart."
        else:
            artifact = self._role_report_artifact(user, normalized)

        if role == "administrator" and artifact.get("reportingDataset"):
            reply = f"Built “{artifact['title']}” from the governed PostgreSQL reporting mart."
        artifact["query"] = message
        artifact["pinKey"] = ":".join((
            artifact.get("reportType", "role_report"),
            artifact.get("chartType", "chart"),
            artifact.get("source", {}).get("metric", "portfolio"),
        ))
        return {"reply": reply, "context": context, "blocks": [{"type": "chart", "artifact": artifact}]}
