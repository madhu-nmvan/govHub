"""Tells a governance team its questionnaire changed — server-to-server.

Replaces a browser `fetch()` in AdminWorkspace.jsx that never once worked:
the relay's own security boundary (`_ux_path_is_public` in local_server.py)
deliberately blocks anything under `/admin/*` from the public browser-facing
passthrough, so the call 404'd before reaching the engine; and even past
that, it sent the Administration team id straight to an endpoint that checks
against the engine's own scheme and 404s on anything else. Neither failure
was visible, because the original call never checked its response.

This runs from task_admin_backend itself, which the relay's boundary exists
to protect FROM the browser, not to protect the engine from — a
server-to-server call bypasses it entirely, correctly, the same way
local_server.py's own `_send_ux_api` reaches the engine for every other
authenticated request.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.request

from govhub.workspace.services.governance_source import engine_team_id

logger = logging.getLogger(__name__)

_ENGINE_BASE = os.getenv("GOVHUB_UX_ENGINE_URL", "http://127.0.0.1:8000")


def _post_to_engine(path: str, body: dict) -> bool:
    req = urllib.request.Request(
        f"{_ENGINE_BASE}{path}",
        method="POST",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return 200 <= resp.status < 300


def notify_questionnaire_published(
    *, admin_team_id: str, team_name: str, version: int | None,
    before: list[dict], after: list[dict],
) -> None:
    """Best-effort. A questionnaire is published whether or not the bell
    rings — a failed notification must never fail the save that triggered it,
    which is why every real failure here is logged and swallowed, not raised.
    """
    real_id = engine_team_id(admin_team_id)
    if real_id is None:
        # This admin team was never transcribed from the source workbook, so
        # there is no engine-side team to tell — not an error, just nothing
        # downstream that could act on it.
        return

    before_by_id = {q.get("id") or q.get("questionId"): q.get("text") for q in (before or [])}
    after_by_id = {q.get("id") or q.get("questionId"): q.get("text") for q in (after or [])}
    added = sum(1 for qid in after_by_id if qid not in before_by_id)
    reworded = sum(
        1 for qid in after_by_id
        if qid in before_by_id and before_by_id[qid] != after_by_id[qid]
    )
    removed = sum(1 for qid in before_by_id if qid not in after_by_id)
    if not (added or reworded or removed):
        return  # a save that changed nothing is not news

    try:
        _post_to_engine("/admin/question-bank/team-published", {
            "teamId": real_id, "teamName": team_name, "version": version,
            "added": added, "reworded": reworded, "removed": removed,
        })
    except Exception as exc:  # noqa: BLE001 - genuinely must never propagate
        logger.warning("Could not notify %s (%s) of a questionnaire change: %s", real_id, admin_team_id, exc)
