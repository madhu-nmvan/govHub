"""
Demo accounts. No authentication, by design and only for the demo.

Every governance team in the published catalog gets one reviewer account, and
there is a single submitter. The client sends whichever it picked as
`X-GovHub-Actor`; the server trusts it completely.

This is a stand-in for the real thing, not a simplification of it. In the
deployed architecture identity is an Okta JWT validated by a Lambda
Authorizer, and the team a reviewer may act for comes from their AD group —
see the security note in app/deps.py. Nothing here should outlive the demo,
which is why it is one file with no persistence: there is no account table to
migrate away from later.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional

from govhub.engine import question_bank as qb

Role = Literal["submitter", "reviewer"]

SUBMITTER_ID = "submitter:demo"


# A named person per governance team, so the demo reads like people doing
# work rather than roles addressing each other. Any team not listed falls
# back to a generated name — the catalog is published reference data and can
# gain a team without this file being edited.
REVIEWER_NAMES: dict[str, str] = {
    "ai_program_office": "Priya Raghunathan",
    "catalyst_lpac": "Demo Reviewer",
    "cloud_intake": "Dana Okonkwo",
    "compliance_technology": "Elena Vasquez",
    "corporate_comms": "Tom Bradley",
    "data_use_enablement": "Aisha Rahman",
    "edom": "Greg Sullivan",
    "enterprise_architecture": "Nina Chowdhury",
    "enterprise_standards_governance": "Robert Klein",
    "fgs_fep_wellpoint": "Carla Mendes",
    "legal_data_gov_privacy": "Jonathan Pierce",
    "legal_technology_ai": "Meera Krishnan",
    "legal_tech_commercialization": "David Osei",
    "legal_tech_new_novel": "Hannah Whitfield",
    "oagc": "Rajiv Menon",
    "on_prem_hosting": "Stefan Lindqvist",
    "occo": "Yolanda Price",
    "privacy": "Miriam Fontaine",
    "procurement": "Kevin Duarte",
    "responsible_ai": "Sofia Almeida",
    "sec_infosec_office": "Daniel Osei",
    "sec_pci": "Andre Lambert",
    "sec_vsrm": "Rachel Torres",
}

SUBMITTER_NAME = "Rachel Alvarez"


@dataclass(frozen=True)
class Account:
    actorId: str
    role: Role
    displayName: str
    # The person. `displayName` is what a header shows; this is who they are.
    personName: str = ""
    # Reviewer accounts only: the one team this account may act for. Every
    # write checks it, so a reviewer cannot decide for a team they do not
    # belong to even though anyone can claim any account.
    teamId: Optional[str] = None
    teamName: Optional[str] = None
    initials: str = ""


def _initials(name: str) -> str:
    """Initials of the PERSON, which is what an avatar should carry — team
    initials would make twenty-three avatars that all look like acronyms."""
    parts = [p for p in name.replace("-", " ").replace("/", " ").split() if p[:1].isalnum()]
    return "".join(p[0] for p in parts[:2]).upper() or "GV"


def _fallback_name(team_id: str) -> str:
    """A team added to the catalog after this file was written still gets a
    person rather than a blank."""
    return team_id.replace("_", " ").title() + " Reviewer"


def directory() -> list[Account]:
    """One submitter plus one reviewer per team, ordered as the catalog is."""
    out = [
        Account(
            actorId=SUBMITTER_ID,
            role="submitter",
            displayName=SUBMITTER_NAME,
            personName=SUBMITTER_NAME,
            initials=_initials(SUBMITTER_NAME),
        )
    ]
    for team in qb.teams():
        name = REVIEWER_NAMES.get(team["teamId"]) or _fallback_name(team["teamId"])
        out.append(
            Account(
                actorId=f"reviewer:{team['teamId']}",
                role="reviewer",
                displayName=name,
                personName=name,
                teamId=team["teamId"],
                teamName=team["teamName"],
                initials=_initials(name),
            )
        )
    return out


def resolve(actor_id: Optional[str]) -> Account:
    """The account for a raw actor header, defaulting to the submitter.

    Unknown ids fall back rather than 401 — this is a demo with no login, and
    a stale localStorage value should drop you at the submitter rather than
    at an error page.
    """
    if actor_id:
        for a in directory():
            if a.actorId == actor_id:
                return a
    return directory()[0]


def resolve_or_none(actor_id: str) -> Optional[Account]:
    """`resolve` for display, where an unknown id is not worth an exception.

    Used when turning a stored actorId back into a person's name — a stale id
    should degrade to showing the raw value, never break the response that was
    trying to be helpful about it.
    """
    try:
        return resolve(actor_id)
    except Exception:
        return None
