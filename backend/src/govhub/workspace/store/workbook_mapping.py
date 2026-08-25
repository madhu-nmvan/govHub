"""Read the supplied governance workbook without executing Excel content.

Only Open XML worksheet/shared-string parts are inspected. External links,
formulas, macros, embedded objects, and relationships are never followed.
"""

from __future__ import annotations

import hashlib
import re
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET


SHEET_NS = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
PACKAGE_REL_NS = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}
OFFICE_REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"

# The Status sheet is the future-state team roster. Some teams intentionally
# share one detailed worksheet while remaining separate teams in Admin.
# ``sla_names`` point to the authoritative Current State SLAs Worksheet; a
# missing name means that the workbook does not define a current SLA yet.
TEAM_CATALOG = [
    ("TEAM-AIPO", "AI Program Office", "AI Program Office", ["AI Program Office"]),
    ("TEAM-LEGAL-AI", "Legal - Technology-AI", "Legal-Tech-AI", ["Legal - Technology-AI"]),
    ("TEAM-RAI", "Responsible AI (includes internal and external)", "RAI", ["Responsible AI (Internal solution)", "Responsible AI (Vendor solution)"]),
    ("TEAM-CAT", "Catalyst-LPAC Business Unit/Regulatory Review", "Catalyst", ["Catalyst-LPAC Business Unit/Regulatory Review"]),
    ("TEAM-COMP", "Compliance - Technology", "Compliance-Tech", ["Compliance - Technology"]),
    ("TEAM-COMMS", "Corporate Communications", "Corporate Comms", ["Corporate Communications"]),
    ("TEAM-FGS", "Federal Government Solutions (FGS) Home Office", "FGS-FEP-WellPoint", ["Federal Government Solutions (FGS) Home Office"]),
    ("TEAM-LEGAL-IP", "Legal - Intellectual Property", "Legal-IP", ["Legal - Intellectual Property"]),
    ("TEAM-LEGAL-COMM", "Legal - Technology-Commercialization", "Legal-Tech-Commercialization", ["Legal - Technology-Commercialization"]),
    ("TEAM-LEGAL-NOVEL", "Legal - Technology-Novel or High Risk Tech", "Legal-Tech-NewNovel", ["Legal - Technology-Novel or High Risk Tech"]),
    ("TEAM-NGS", "National Government Solutions (NGS)", "FGS-FEP-WellPoint", ["National Government Solutions (NGS)"]),
    ("TEAM-OCCO", "Outbound Comm Compliance (OCCO)", "OCCO", ["Outbound Comm Compliance (OCCO)"]),
    ("TEAM-WELLPOINT", "WellPoint Federal", "FGS-FEP-WellPoint", ["WellPoint Federal"]),
    ("TEAM-FEP", "Anthem Federal Employees Program (FEP)", "FGS-FEP-WellPoint", ["Federal Government Solutions (FGS) Home Office"]),
    ("TEAM-CLOUD", "Cloud Intake", "Cloud Intake-Adoption NEXTGEN", ["Cloud Intake"]),
    ("TEAM-ESG", "Enterprise Standards Governance (ESG)", "ESG", ["Enterprise Standards Governance (ESG)"]),
    ("TEAM-ESG-EVAL", "ESG Evaluation", "ESG", ["ESG Evaluation"]),
    ("TEAM-ONPREM", "On-Prem/Hybrid Cloud/Private Hosting", "OnPremHosting", ["On-Prem/Hybrid Cloud/Private Hosting"]),
    ("TEAM-EA", "Enterprise Architecture", "EA", []),
    ("TEAM-DUE", "Data Use Enablement (DUE)", "DUE", ["Data Use Enablement (DUE)"]),
    ("TEAM-EDAARB", "EDA ARB", "EDAARB", ["EDA ARB"]),
    ("TEAM-LEGAL-PRIV", "Legal - Data Governance & Privacy", "Legal-DataGovPrivacy", ["Legal - Data Governance & Privacy"]),
    ("TEAM-PRIV", "Privacy - PIA", "Privacy", ["Privacy - PIA"]),
    ("TEAM-CLOUD-SEC", "InfoSec - Cloud Security", "SecESA-Cloud", ["InfoSec - Cloud Security"]),
    ("TEAM-DR", "InfoSec - Disaster Recovery (App Security)", "SecESA-Cloud", ["InfoSec - Disaster Recovery (App Security)"]),
    ("TEAM-ESA", "InfoSec - Enterprise Security Architecture", "SecESA-Cloud", ["InfoSec - Enterprise Security Architecture"]),
    ("TEAM-IAM", "InfoSec - Identity and Access Management", "SecIAM", ["InfoSec - Identity and Access Management"]),
    ("TEAM-INFO", "InfoSec - Information Security Office", "SecInfoSecOffice", ["InfoSec - Information Security Office"]),
    ("TEAM-PCI", "InfoSec - Payment Card Industry (PCI)", "SecPCI", ["InfoSec - Payment Card Industry (PCI)"]),
    ("TEAM-VSRM", "InfoSec - Vendor Security Risk Management (VSRM)", "SecVSRM", ["InfoSec - Vendor Security Risk Management (VSRM)"]),
    ("TEAM-EDOM", "EDOM", "EDOM", ["EDOM"]),
    ("TEAM-CLINICAL", "Clinical Partnership Review", None, ["Clinical Partnership Review"]),
    ("TEAM-LEGAL-PROC", "Legal - Procurement", "Procurement-LegalProcurement", ["Legal - Procurement"]),
    ("TEAM-OAGC", "Offshore Advisory and Governance Committee (OAGC)", "OAGC", ["Offshore Oversight Committee (OOC)"]),
    ("TEAM-PROC", "Procurement", "Procurement-LegalProcurement", ["Procurement"]),
]


def _column_index(reference: str) -> int:
    match = re.match(r"[A-Z]+", reference)
    if not match:
        return 0
    value = 0
    for letter in match.group(0):
        value = value * 26 + ord(letter) - 64
    return value - 1


def _rows(archive: zipfile.ZipFile, path: str, shared: list[str]) -> list[list[str]]:
    root = ET.fromstring(archive.read(path))
    result: list[list[str]] = []
    for row in root.findall("x:sheetData/x:row", SHEET_NS):
        values: dict[int, str] = {}
        for cell in row.findall("x:c", SHEET_NS):
            value_node = cell.find("x:v", SHEET_NS)
            inline_node = cell.find("x:is", SHEET_NS)
            if value_node is None and inline_node is None:
                continue
            raw = "".join(inline_node.itertext()) if inline_node is not None else value_node.text or ""
            if cell.attrib.get("t") == "s" and raw.isdigit():
                raw = shared[int(raw)]
            values[_column_index(cell.attrib.get("r", "A1"))] = raw.strip()
        width = max(values, default=-1) + 1
        result.append([values.get(index, "") for index in range(width)])
    return result


def _question_id(text: str) -> str:
    normalized = " ".join(text.lower().split())
    return f"Q-{hashlib.sha1(normalized.encode()).hexdigest()[:12].upper()}"


def _most_common(values: list[int], fallback: int) -> int:
    if not values:
        return fallback
    frequencies = Counter(values)
    return sorted(frequencies, key=lambda item: (-frequencies[item], item))[0]


def _positive_days(value: str) -> int | None:
    match = re.search(r"\b(\d{1,3})\b", value or "")
    if not match:
        return None
    days = int(match.group(1))
    return days if 0 < days <= 365 else None


def _normalized_name(value: str) -> str:
    return "".join(character for character in value.casefold() if character.isalnum())


def _current_sla_catalog(rows: list[list[str]]) -> dict[str, dict[str, Any]]:
    """Read the workbook's explicitly named current-state SLA table."""
    result: dict[str, dict[str, Any]] = {}
    for row in rows[1:]:
        name = row[1].strip() if len(row) > 1 else ""
        if not name:
            continue
        raw_days = row[2].strip() if len(row) > 2 else ""
        unit_text = row[3].strip().casefold() if len(row) > 3 else ""
        days = _positive_days(raw_days)
        unit = "BUSINESS_DAYS" if "business" in unit_text else "CALENDAR_DAYS" if "calendar" in unit_text else None
        result[_normalized_name(name)] = {
            "days": days,
            "unit": unit,
            "status": "CONFIGURED" if days is not None and unit is not None else "TBD",
        }
    return result


def read_trigger_mapping(source: str | Path) -> dict[str, Any]:
    """Return teams, concrete questions, and team-question mappings."""
    source_path = Path(source)
    with zipfile.ZipFile(source_path) as archive:
        if "xl/vbaProject.bin" in archive.namelist():
            raise ValueError("Macro-enabled workbooks are not accepted")
        shared_root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
        shared = ["".join(node.itertext()) for node in shared_root.findall("x:si", SHEET_NS)]
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {
            item.attrib["Id"]: item.attrib["Target"]
            for item in relationships.findall("r:Relationship", PACKAGE_REL_NS)
        }
        sheet_paths: dict[str, str] = {}
        for sheet in workbook.findall("x:sheets/x:sheet", SHEET_NS):
            target = targets[sheet.attrib[OFFICE_REL_ID]].lstrip("/")
            sheet_paths[sheet.attrib["name"]] = target if target.startswith("xl/") else f"xl/{target}"

        current_sla_path = sheet_paths.get("Current State SLAs Worksheet")
        current_slas = _current_sla_catalog(_rows(archive, current_sla_path, shared)) if current_sla_path else {}
        questions: dict[str, dict[str, Any]] = {}
        teams: list[dict[str, Any]] = []
        mappings: dict[str, list[str]] = {}
        for team_id, display_name, sheet_name, sla_names in TEAM_CATALOG:
            path = sheet_paths.get(sheet_name) if sheet_name else None
            rows = _rows(archive, path, shared) if path else []
            matrix_index = next((
                index for index, row in enumerate(rows)
                if len(row) > 3 and {value.strip().lower() for value in row[1:12]} >= {"ai poc", "ai pilot", "ai production"}
            ), None)
            sla_entries = [current_slas[_normalized_name(name)] for name in sla_names if _normalized_name(name) in current_slas]
            sla_days = [entry["days"] for entry in sla_entries if entry["days"] is not None]
            sla_units = [entry["unit"] for entry in sla_entries if entry["unit"]]
            default_sla = _most_common(sla_days, 0) or None
            sla_unit = Counter(sla_units).most_common(1)[0][0] if sla_units else None
            sla_status = "CONFIGURED" if default_sla is not None and sla_unit is not None else "TBD"
            tiered = {"LOW": default_sla, "MEDIUM": default_sla, "HIGH": default_sla}
            question_ids: list[str] = []
            if matrix_index is not None:
                for row in rows[matrix_index + 1:]:
                    text = row[0].strip() if row else ""
                    if len(text) < 3 or text.lower() in {"question", "questions", "questionnaire"}:
                        continue
                    question_id = _question_id(text)
                    if question_id not in questions:
                        questions[question_id] = {
                            "id": question_id,
                            "text": text,
                            "sourceSheets": [sheet_name],
                        }
                    elif sheet_name not in questions[question_id]["sourceSheets"]:
                        questions[question_id]["sourceSheets"].append(sheet_name)
                    question_ids.append(question_id)
            question_ids = list(dict.fromkeys(question_ids))
            teams.append({
                "id": team_id,
                "name": display_name,
                "sourceSheet": sheet_name,
                "defaultSlaDays": default_sla,
                "tieredSlaDays": tiered,
                "slaUnit": sla_unit,
                "slaStatus": sla_status,
                "questionCount": len(question_ids),
            })
            mappings[team_id] = question_ids

    return {
        "source": source_path.name,
        "teams": sorted(teams, key=lambda item: item["name"].lower()),
        "questions": sorted(questions.values(), key=lambda item: item["text"].lower()),
        "mappings": mappings,
    }
