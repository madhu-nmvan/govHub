#!/usr/bin/env python3
"""Synchronize the published routing rules with the workbook Trigger Logic.

The per-team request-type matrix says whether a team participates in a service
catalog in general; it is not the activation rule.  The actual rules live on
the ``Trigger Logic`` sheet.  Earlier seed data treated several matrix cells
as unconditional activation, which made a clean vendor renewal wake AI,
Privacy, PCI, VSRM, OAGC and other teams even when its answers explicitly
ruled them out.

This script keeps the rule correction reproducible while leaving the team
question text (ingested verbatim from the workbook tabs) untouched.

Run: python scripts/sync_trigger_rules.py [--check]
"""
from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / "backend/src/govhub/engine/seed/teams.json"

PRODUCTION = "Production for Go-Live Deployment"
PILOT = "Pilot for Pre-Production Testing or Small-Scale Production Deployment"
NO_OFFSHORE = "1. No offshore resources will be used"
NO_DEPLOYMENT = "No Data Center Deployment Location"


def condition(field: str, op: str, value=None) -> dict:
    out = {"field": field, "op": op}
    if op != "exists":
        out["value"] = value
    return out


REQUEST_EXISTS = condition("request_type", "exists")


def rule(
    rule_id: str,
    engagement: str,
    risk_tier: str,
    sla_hours: int,
    *conditions: dict,
    source: str,
) -> dict:
    return {
        "ruleId": rule_id,
        "engagement": engagement,
        "riskTier": risk_tier,
        "slaHours": sla_hours,
        # Request type is a required intake fact, but it is not itself an
        # activation shortcut.  ``exists`` keeps it as the first question and
        # lets the same workbook trigger apply to both request types.
        "allOf": [REQUEST_EXISTS, *conditions],
        "sourceText": source,
    }


def request_rule(
    rule_id: str,
    request_type: str,
    engagement: str,
    risk_tier: str,
    sla_hours: int,
    *conditions: dict,
    source: str,
) -> dict:
    return {
        "ruleId": rule_id,
        "engagement": engagement,
        "riskTier": risk_tier,
        "slaHours": sla_hours,
        "allOf": [condition("request_type", "eq", request_type), *conditions],
        "sourceText": source,
    }


def compliance_rules() -> list[dict]:
    """Workbook rows 19-26: any two available conditions activate the team.

    Five of the seven authored inputs exist in the current intake bank.  The
    two rows labelled NEW do not have published intake question IDs yet, so
    they cannot safely participate until the workbook publishes them.
    Expanding the threshold into pairs keeps the rule engine's ordinary
    all-of/any-rule semantics and makes partial-knowledge behavior explicit.
    """
    available = [
        ("gi13", condition("GI.13", "eq", "Yes")),
        ("vendor", condition("PI.1", "eq", True)),
        (
            "hosting",
            condition(
                "D.3",
                "includes_any",
                [
                    "ElevanceHealth Hosted – Elevance Health Cloud Instance",
                    "Kyndryl Managed",
                    "Subsidiary Hosted - Cloud",
                    "Subsidiary Hosted - Internally Hosted Data Center",
                    "Vendor Hosted - Vendor Servers or Vendor Cloud (SaaS)",
                ],
            ),
        ),
        ("protected_data", condition("D.9", "eq", True)),
        ("ai", condition("AI.1", "eq", True)),
    ]
    source = (
        "Trigger Logic rows 19-26: Compliance-Technology activates when any TWO "
        "published conditions are Yes (GI.13, PI.1, hosted deployment, D.9, AI.1)."
    )
    return [
        rule(
            f"r_comptech_{left[0]}_{right[0]}",
            "approver",
            "HIGH",
            360,
            left[1],
            right[1],
            source=source,
        )
        for left, right in itertools.combinations(available, 2)
    ]


def published_rules() -> dict[str, list[dict]]:
    prod = condition("GI.1", "eq", PRODUCTION)
    no_offshore_values = [
        "2. New offshore resources will be used",
        "3. Work will be moved from onshore to offshore resources",
        "4. Responsibilities of existing offshore resources will be expanded",
        "5. Work will be transferred between offshore teams",
    ]
    return {
        "ai_program_office": [
            rule(
                "r_aipo_ai",
                "approver",
                "MED",
                360,
                condition("AI.1", "eq", True),
                source="Trigger Logic rows 4-7: AI.1 = YES (or V.3 = YES).",
            )
        ],
        # The Catalyst trigger begins with a NEW question that has no
        # published intake ID.  Empty is safer than the previous EDU-wide
        # activation: an unavailable predicate must not be guessed true.
        "catalyst_lpac": [],
        "corporate_comms": [
            rule(
                "r_comms_benefit",
                "informed",
                "LOW",
                120,
                prod,
                condition("MPI.4", "eq", True),
                source="Trigger Logic rows 27-32: Production AND MPI.4 = YES.",
            ),
            rule(
                "r_comms_friction",
                "informed",
                "LOW",
                120,
                prod,
                condition("MPI.5", "eq", True),
                source="Trigger Logic rows 27-32: Production AND MPI.5 = YES.",
            ),
        ],
        "compliance_technology": compliance_rules(),
        "cloud_intake": [
            rule(
                "r_cloud_prod",
                "informed",
                "LOW",
                120,
                prod,
                condition(
                    "D.3",
                    "includes_any",
                    ["ElevanceHealth Hosted – Elevance Health Cloud Instance"],
                ),
                source="Trigger Logic rows 12-15: Elevance-hosted cloud AND Production.",
            )
        ],
        "data_use_enablement": [
            rule(
                "r_due_proxy_identifier",
                "approver",
                "HIGH",
                120,
                condition(
                    "RBI.7",
                    "includes_any",
                    ["MCID (Master Consumer Identifier)", "Proxy ID"],
                ),
                source="Trigger Logic rows 33-37: RBI.7 includes MCID OR Proxy ID.",
            ),
            *[
                rule(
                    f"r_due_prod_{field.lower().replace('.', '_')}_{str(value).lower()}",
                    "approver",
                    "HIGH",
                    120,
                    prod,
                    condition(field, "eq", value),
                    source=(
                        "Trigger Logic rows 38-52: Production AND one of GI.12, "
                        "LOB.3, MPI.4, MPI.5, PI.4, D.7, or D.8 = NO."
                    ),
                )
                for field, value in [
                    ("GI.12", True),
                    ("MPI.4", True),
                    ("MPI.5", True),
                    ("PI.4", True),
                    ("D.7", True),
                    ("D.8", False),
                ]
            ],
        ],
        "fgs_fep_wellpoint": [
            rule(
                "r_federal_fep",
                "approver",
                "MED",
                168,
                prod,
                condition("LOB.1", "includes_any", ["Anthem Federal Employee Program (FEP)"]),
                source="Trigger Logic rows 8-11: Production AND FEP line of business.",
            ),
            rule(
                "r_federal_fgs",
                "approver",
                "MED",
                168,
                prod,
                condition("LOB.1", "includes_any", ["Federal Government Services (FGS)"]),
                source="Trigger Logic rows 83-86: Production AND FGS line of business.",
            ),
            rule(
                "r_federal_wellpoint",
                "approver",
                "MED",
                168,
                prod,
                condition("LOB.1", "includes_any", ["WellPoint"]),
                source="Trigger Logic rows 161-164: Production AND WellPoint Federal.",
            ),
        ],
        # GI.16 is referenced by the workbook but is not in the published
        # intake bank.  Do not substitute request type for the missing fact.
        "enterprise_architecture": [],
        "edom": [
            rule(
                "r_edom_sensitive_vendor",
                "informed",
                "LOW",
                120,
                condition("PI.4", "eq", True),
                source="Trigger Logic rows 55-66: PI.4 = YES (one of EDOM's OR conditions).",
            ),
            rule(
                "r_edom_member_provider",
                "informed",
                "LOW",
                120,
                condition("MPI.1", "eq", True),
                source="Trigger Logic rows 55-66: MPI.1 = YES (one of EDOM's OR conditions).",
            ),
        ],
        "enterprise_standards_governance": [
            rule(
                "r_esg_pilot",
                "approver",
                "MED",
                1080,
                condition("PI.5", "eq", True),
                condition("GI.1", "eq", PILOT),
                source="Trigger Logic rows 71-82: new/unapproved software for Pilot or Production.",
            ),
            rule(
                "r_esg_prod",
                "approver",
                "MED",
                1080,
                condition("PI.5", "eq", True),
                prod,
                source="Trigger Logic rows 71-82: new/unapproved software for Pilot or Production.",
            ),
        ],
        "legal_data_gov_privacy": [
            rule(
                "r_ldgp_external_pi",
                "approver",
                "HIGH",
                360,
                condition("D.6", "eq", True),
                source="Trigger Logic rows 87-90: D.6 = YES OR D.9 = YES.",
            ),
            rule(
                "r_ldgp_protected_data",
                "approver",
                "HIGH",
                360,
                condition("D.9", "eq", True),
                source="Trigger Logic rows 87-90: D.6 = YES OR D.9 = YES.",
            ),
        ],
        "legal_technology_ai": [
            rule(
                "r_ltai_ai",
                "approver",
                "MED",
                960,
                condition("AI.1", "eq", True),
                source="Trigger Logic rows 109-110: AI.1 = YES.",
            )
        ],
        "legal_tech_commercialization": [
            rule(
                "r_ltc_external_client",
                "approver",
                "MED",
                120,
                condition("GI.9", "eq", True),
                source="Trigger Logic rows 117-118: GI.9 = YES.",
            )
        ],
        "legal_tech_new_novel": [
            rule(
                "r_ltnn_novel",
                "approver",
                "MED",
                1440,
                condition("GI.11", "eq", True),
                source="Trigger Logic rows 111-116: GI.11, GI.12, or GI.16 = YES.",
            ),
            rule(
                "r_ltnn_unique_use",
                "approver",
                "MED",
                1440,
                condition("GI.12", "eq", True),
                source="Trigger Logic rows 111-116: GI.11, GI.12, or GI.16 = YES.",
            ),
        ],
        "occo": [
            request_rule(
                "r_occo_edu",
                "Expansion of Data Use",
                "approver",
                "MED",
                120,
                prod,
                condition("MPI.1", "eq", True),
                condition("MPI.9", "eq", True),
                source="Trigger Logic rows 123-128: Production AND MPI.1 = YES AND MPI.9 = YES.",
            ),
            request_rule(
                "r_occo_svr",
                "Software Vendor Renewals",
                "informed",
                "LOW",
                120,
                prod,
                condition("MPI.1", "eq", True),
                condition("MPI.9", "eq", True),
                source="Trigger Logic rows 123-128: Production AND MPI.1 = YES AND MPI.9 = YES.",
            ),
        ],
        "oagc": [
            rule(
                "r_oagc_offshore",
                "approver",
                "MED",
                672,
                condition("O.1", "includes_any", no_offshore_values),
                source="Trigger Logic rows 129-136: O.1 includes a planned offshore change.",
            )
        ],
        "on_prem_hosting": [
            rule(
                "r_onprem_prod",
                "approver",
                "MED",
                120,
                prod,
                condition(
                    "D.3",
                    "includes_any",
                    ["Kyndryl Managed", "Subsidiary Hosted - Internally Hosted Data Center"],
                ),
                source=(
                    "Trigger Logic rows 137-142 plus the published D.3 internal-hosting option: "
                    "Production AND internal/private hosting."
                ),
            )
        ],
        "privacy": [
            rule(
                "r_privacy_external_pi",
                "approver",
                "HIGH",
                480,
                condition("D.6", "eq", True),
                source="Trigger Logic rows 145-148: D.6 = YES OR D.9 = YES.",
            ),
            rule(
                "r_privacy_protected_data",
                "approver",
                "HIGH",
                480,
                condition("D.9", "eq", True),
                source="Trigger Logic rows 145-148: D.6 = YES OR D.9 = YES.",
            ),
        ],
        "procurement": [
            rule(
                "r_proc_vendor",
                "approver",
                "MED",
                120,
                condition("PI.1", "eq", True),
                source="Trigger Logic rows 143-144: vendor involved (PI.1 = YES).",
            )
        ],
        "responsible_ai": [
            rule(
                "r_rai_ai",
                "informed",
                "LOW",
                120,
                condition("AI.1", "eq", True),
                source="Trigger Logic rows 159-160: AI.1 = YES.",
            )
        ],
        "sec_infosec_office": [
            rule(
                "r_iso_prod",
                "approver",
                "MED",
                720,
                prod,
                source="Trigger Logic rows 151-152: GI.1 = Production.",
            )
        ],
        "sec_pci": [
            request_rule(
                "r_pci_edu",
                "Expansion of Data Use",
                "informed",
                "LOW",
                1080,
                condition("D.5", "eq", True),
                source="Trigger Logic rows 153-154: D.5 payment-card scope = YES.",
            ),
            request_rule(
                "r_pci_svr",
                "Software Vendor Renewals",
                "approver",
                "HIGH",
                1080,
                condition("D.5", "eq", True),
                source="Trigger Logic rows 153-154: D.5 payment-card scope = YES.",
            ),
        ],
        "sec_vsrm": [
            rule(
                "r_vsrm_sensitive_vendor",
                "approver",
                "HIGH",
                720,
                condition("PI.4", "eq", True),
                source=(
                    "Trigger Logic rows 155-158: vendor/delegate access to sensitive "
                    "information (PI.4 = YES; vendor identity is captured downstream)."
                ),
            )
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    teams = json.loads(SEED.read_text(encoding="utf-8"))
    rules = published_rules()
    team_ids = {team["teamId"] for team in teams}
    if set(rules) != team_ids:
        missing = sorted(team_ids - set(rules))
        extra = sorted(set(rules) - team_ids)
        raise SystemExit(f"rule coverage mismatch; missing={missing}, extra={extra}")

    changed = []
    for team in teams:
        replacement = rules[team["teamId"]]
        if team.get("rules") != replacement:
            changed.append(team["teamId"])
            team["rules"] = replacement

    if args.check:
        if changed:
            raise SystemExit("trigger rules are stale for: " + ", ".join(changed))
        print(f"trigger rules are current ({len(teams)} teams)")
        return 0

    SEED.write_text(json.dumps(teams, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"updated {len(changed)} teams in {SEED}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
