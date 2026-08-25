#!/usr/bin/env python3
"""Write an audit workbook showing EXACTLY how the seed was derived from the
governance source workbook, so the interpretation can be checked by eye.

The seeding rule is an inference, not a documented legend: the source has no
key saying "X = applies, N/A = does not". It was read off the vocabulary
teams actually used in the applicability columns. That inference deserves to
be inspectable rather than buried in a script, so every row here shows the
RAW cell value next to the verdict it produced.

Output: ~/Downloads/AUDIT-team-questions.xlsx
"""
from __future__ import annotations

import collections
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "docs/OneDrive_1_7-29-2026/Gov Team Reqs by Service Catalog Types.xlsx"
OUT = Path.home() / "Downloads/AUDIT-team-questions.xlsx"

EDU = "Expansion of Data Use"
SVR = "Software Vendor Renewals"
NOT_APPLICABLE = {"", "n/a", "na", "no", "none", "-", "–"}

SKIP = {
    "Instructions", "Status", "Process Documentation", "Raw Data",
    "Current State SLAs Worksheet", "Intake Questions", "Trigger Logic",
    "Artifact Map", "TEMPLATE", "All Gov Team Qs",
}

HDR_FILL = PatternFill("solid", fgColor="2F2F35")
HDR_FONT = Font(color="FFFFFF", bold=True, size=10)
YES_FILL = PatternFill("solid", fgColor="D9F2E3")   # applies
NO_FILL = PatternFill("solid", fgColor="F3F3F4")    # does not apply
FLAG_FILL = PatternFill("solid", fgColor="FFE9C7")  # judgement call


def norm(v) -> str:
    return "" if v is None else str(v).strip()


def applies(cell) -> bool:
    return norm(cell).lower() not in NOT_APPLICABLE


def is_edge(cell) -> bool:
    """A value my rule handles bluntly: conditional text, typos, qualifiers.
    These are the cells worth a governance owner's eye."""
    v = norm(cell)
    if not v:
        return False
    return v.lower() not in {"x", "yes", "n/a", "no", "na"}


def style_header(ws, row=1):
    for c in ws[row]:
        c.fill = HDR_FILL
        c.font = HDR_FONT
        c.alignment = Alignment(vertical="center", wrap_text=True)
    ws.freeze_panes = ws.cell(row=row + 1, column=1)


def autosize(ws, widths):
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w


def main() -> int:
    wb = openpyxl.load_workbook(SRC, data_only=True)
    out = openpyxl.Workbook()

    rows_all: list[tuple] = []
    per_team: dict[str, dict] = {}
    edges: list[tuple] = []

    for tab in wb.sheetnames:
        if tab in SKIP:
            continue
        rows = list(wb[tab].iter_rows(values_only=True))
        hi = None
        for i, r in enumerate(rows):
            labels = {norm(c) for c in r}
            if EDU in labels and SVR in labels:
                hi = i
                break
        if hi is None:
            per_team[tab] = {"catalog": 0, "edu": 0, "svr": 0, "note": "no questionnaire block"}
            continue

        hdr = rows[hi]
        ec = next((j for j, h in enumerate(hdr) if norm(h) == EDU), None)
        sc = next((j for j, h in enumerate(hdr) if norm(h) == SVR), None)

        catalog = edu_n = svr_n = 0
        for r in rows[hi + 1 :]:
            q = norm(r[0])
            if not q:
                continue
            catalog += 1
            ev = r[ec] if ec is not None and ec < len(r) else None
            sv = r[sc] if sc is not None and sc < len(r) else None
            e_ok, s_ok = applies(ev), applies(sv)
            edu_n += e_ok
            svr_n += s_ok
            rows_all.append((tab, q, norm(ev), "APPLIES" if e_ok else "not asked",
                             norm(sv), "APPLIES" if s_ok else "not asked"))
            if is_edge(ev) or is_edge(sv):
                edges.append((tab, q, norm(ev), norm(sv),
                              "treated as APPLIES — conditional/qualified text, not a plain X or N/A"))
        per_team[tab] = {"catalog": catalog, "edu": edu_n, "svr": svr_n, "note": ""}

    # --- Summary -----------------------------------------------------------
    ws = out.active
    ws.title = "Summary"
    ws.append(["Team tab", "Questions in tab (catalog)", "Apply to EDU", "Apply to SVR", "Note"])
    style_header(ws)
    for tab, d in sorted(per_team.items(), key=lambda kv: -kv[1]["catalog"]):
        ws.append([tab, d["catalog"], d["edu"], d["svr"], d["note"]])
        r = ws.max_row
        # Highlight the teams where catalog and relevant diverge — the whole
        # reason the three-number display exists.
        if d["catalog"] and (d["edu"] != d["catalog"] or d["svr"] != d["catalog"]):
            for c in ws[r]:
                c.fill = FLAG_FILL
    autosize(ws, [34, 24, 14, 14, 30])

    # --- EDOM, the case in question ----------------------------------------
    ws = out.create_sheet("EDOM (all 58)")
    ws.append(["#", "Question text (verbatim)", "EDU cell", "verdict", "SVR cell", "verdict"])
    style_header(ws)
    n = 0
    for tab, q, ev, e_ok, sv, s_ok in rows_all:
        if tab != "EDOM":
            continue
        n += 1
        ws.append([n, q, ev, e_ok, sv, s_ok])
        for j, verdict in ((4, e_ok), (6, s_ok)):
            ws.cell(row=ws.max_row, column=j).fill = (
                YES_FILL if verdict == "APPLIES" else NO_FILL
            )
    autosize(ws, [5, 90, 12, 12, 12, 12])

    # --- Every question, every team ----------------------------------------
    ws = out.create_sheet("All questions")
    ws.append(["Team tab", "Question text (verbatim)", "EDU cell", "verdict", "SVR cell", "verdict"])
    style_header(ws)
    for row in rows_all:
        ws.append(list(row))
        for j, verdict in ((4, row[3]), (6, row[5])):
            ws.cell(row=ws.max_row, column=j).fill = (
                YES_FILL if verdict == "APPLIES" else NO_FILL
            )
    ws.auto_filter.ref = ws.dimensions
    autosize(ws, [30, 90, 12, 12, 12, 12])

    # --- The cells my rule handles bluntly ---------------------------------
    ws = out.create_sheet("Judgement calls")
    ws.append(["Team tab", "Question", "EDU cell", "SVR cell", "How the seed treats it"])
    style_header(ws)
    ws.append([
        "READ ME", "",
        "", "",
        "The source has NO legend defining these columns. The rule below was inferred "
        "from the vocabulary teams used. Rows here are the ones that do not fit it "
        "cleanly and are worth a governance owner confirming.",
    ])
    for c in ws[2]:
        c.fill = FLAG_FILL
        c.alignment = Alignment(wrap_text=True, vertical="top")
    for row in edges:
        ws.append(list(row))
    autosize(ws, [26, 70, 30, 30, 52])

    # --- The rule itself, stated plainly ------------------------------------
    ws = out.create_sheet("Rule + evidence")
    ws.append(["What", "Detail"])
    style_header(ws)
    counts = collections.Counter()
    for _, _, ev, _, sv, _ in rows_all:
        counts[ev or "(blank)"] += 1
        counts[sv or "(blank)"] += 1
    lines = [
        ("Source file", str(SRC)),
        ("Columns read", f"'{EDU}' and '{SVR}', located by header text, not by fixed index"),
        ("Documented?", "The Instructions sheet says the lower section is where teams "
                        "'indicate which questions apply for each Service Category Type'. "
                        "That defines the columns as APPLICABILITY."),
        ("NOT documented", "There is no legend anywhere stating X = applies / N/A = does not. "
                           "That mapping is INFERRED from the values teams actually used."),
        ("Rule applied", "A cell is 'does not apply' if it is blank or one of: "
                         + ", ".join(sorted(x for x in NOT_APPLICABLE if x))),
        ("", ""),
        ("Observed values", "count across both columns, all team tabs"),
    ]
    for k, v in lines:
        ws.append([k, v])
        ws.cell(row=ws.max_row, column=2).alignment = Alignment(wrap_text=True, vertical="top")
    for val, n in counts.most_common(15):
        ws.append([val, n])
    autosize(ws, [22, 95])

    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.save(OUT)
    print(f"wrote {OUT}")
    print(f"  {len(rows_all)} question rows across {len(per_team)} team tabs")
    print(f"  {len(edges)} judgement-call cells flagged")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
