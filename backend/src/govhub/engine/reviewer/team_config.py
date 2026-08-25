"""
Per-team review configuration — REV-02 and REV-05.

Configuration, not code: the spec says the routing model is "configurable per
team" and the controls link is "maintained". Both live here as data so an
Admin screen can own them later without touching the flow, and so the demo
shows the two models actually behaving differently rather than asserting they
could.

Everything defaults, so a team added to the catalog gets sane behaviour
without an entry.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional

# REV-02, verbatim: "if the team has a designated approval assignee, that
# person is notified first and may reassign within the team; otherwise every
# member of the team's assignment group is notified and any one member may act."
RoutingModel = Literal["assignee", "group"]


@dataclass(frozen=True)
class TeamConfig:
    routingModel: RoutingModel = "group"
    # Named only for `assignee` teams. In the real system this comes from
    # David's per-team role designation (E-94 in the workbook, still an open
    # dependency); here it is the demo account for that team.
    designatedAssignee: Optional[str] = None
    # REV-05: a maintained link to the team's own controls and policy
    # references, so a reviewer checks their criteria without leaving the hub.
    controlsUrl: Optional[str] = None
    controlsLabel: Optional[str] = None


# Only teams that differ from the default need a row. Deliberately sparse:
# a long table of identical values reads as configuration when it is noise.
TEAM_CONFIG: dict[str, TeamConfig] = {
    "ai_program_office": TeamConfig(
        routingModel="assignee",
        designatedAssignee="reviewer:ai_program_office",
        controlsUrl="https://elevance.sharepoint.com/sites/ai-program-office/controls",
        controlsLabel="AI Program Office — review criteria",
    ),
    "privacy": TeamConfig(
        routingModel="assignee",
        designatedAssignee="reviewer:privacy",
        controlsUrl="https://elevance.sharepoint.com/sites/privacy/pia-standards",
        controlsLabel="PIA standards and thresholds",
    ),
    "sec_vsrm": TeamConfig(
        controlsUrl="https://elevance.sharepoint.com/sites/vsrm/irq",
        controlsLabel="Vendor security — Inherent Risk Questionnaire",
    ),
    "sec_pci": TeamConfig(
        controlsUrl="https://elevance.sharepoint.com/sites/pci/dss-scope",
        controlsLabel="PCI DSS scoping guide",
    ),
    "sec_infosec_office": TeamConfig(
        routingModel="assignee",
        designatedAssignee="reviewer:sec_infosec_office",
        controlsUrl="https://elevance.sharepoint.com/sites/infosec/tsrq",
        controlsLabel="Platform Security Architecture — TSRq",
    ),
    "oagc": TeamConfig(
        controlsUrl="https://elevance.sharepoint.com/sites/oagc/offshore-policy",
        controlsLabel="Offshore governance policy",
    ),
    "compliance_technology": TeamConfig(
        controlsUrl="https://elevance.sharepoint.com/sites/compliance/technology-standards",
        controlsLabel="Technology compliance standards",
    ),
    "enterprise_standards_governance": TeamConfig(
        controlsUrl="https://elevance.sharepoint.com/sites/esg/approved-models",
        controlsLabel="ESG approved model list",
    ),
}

DEFAULT = TeamConfig()


def for_team(team_id: str) -> TeamConfig:
    return TEAM_CONFIG.get(team_id, DEFAULT)


def recipients(team_id: str) -> list[str]:
    """Who is told when this team is activated.

    `assignee` returns one person — they are notified first and may reassign.
    `group` returns the team's account, standing in for "every member of the
    assignment group". The demo has one account per team, so the distinction
    is carried in the notification's wording rather than by fanning out to
    people who do not exist here.
    """
    return [f"reviewer:{team_id}"]
