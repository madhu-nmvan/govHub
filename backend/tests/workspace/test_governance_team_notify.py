"""The notification call that tells a governance team its questionnaire moved.

This used to be a browser `fetch()` in AdminWorkspace.jsx, calling
`/task-admin-api/ux/admin/question-bank/team-published`. Two independent
bugs meant it never once worked:

  1. The relay's own security boundary (`_ux_path_is_public` in
     local_server.py) deliberately blocks anything under `/admin/*` from the
     public browser-facing passthrough — by design, to keep admin routes
     server-only. The call 404'd at the relay, before ever reaching the
     engine.
  2. Even server-to-server, it sent the ADMIN team id ("TEAM-AIPO"); the
     engine endpoint checks against ITS OWN scheme ("ai_program_office") and
     404s on anything else.

Neither failure was visible: the fetch call never checked `response.ok`.

The fix moves the call SERVER-TO-SERVER, from task_admin_backend itself
(which is a trusted caller, not subject to the browser-facing boundary), and
resolves the id through governance_team_source before it ever leaves this
process.
"""
from __future__ import annotations

from unittest.mock import patch

import govhub.workspace.services.governance_notify as gtn


def test_a_real_change_posts_to_the_engine_with_the_translated_id():
    with patch.object(gtn, "_post_to_engine") as post:
        post.return_value = True
        gtn.notify_questionnaire_published(
            admin_team_id="TEAM-AIPO", team_name="AI Program Office", version=7,
            before=[{"id": "q1", "text": "A"}],
            after=[{"id": "q1", "text": "A edited"}, {"id": "q2", "text": "New"}],
        )
    assert post.call_count == 1
    (path, body), _ = post.call_args
    assert path == "/admin/question-bank/team-published"
    assert body["teamId"] == "ai_program_office", "must be the ENGINE id, not TEAM-AIPO"
    assert body["added"] == 1 and body["reworded"] == 1 and body["removed"] == 0


def test_no_change_does_not_call_the_engine_at_all():
    with patch.object(gtn, "_post_to_engine") as post:
        gtn.notify_questionnaire_published(
            admin_team_id="TEAM-AIPO", team_name="AI Program Office", version=1,
            before=[{"id": "q1", "text": "A"}], after=[{"id": "q1", "text": "A"}],
        )
    post.assert_not_called()


def test_a_team_never_transcribed_from_the_workbook_is_skipped_not_erred():
    # No engine teamId exists to notify — nothing downstream can act on it.
    with patch.object(gtn, "_post_to_engine") as post:
        gtn.notify_questionnaire_published(
            admin_team_id="TEAM-DOES-NOT-EXIST", team_name="Ad Hoc", version=1,
            before=[], after=[{"id": "q1", "text": "New"}],
        )
    post.assert_not_called()


def test_an_engine_call_failure_never_raises():
    # The questionnaire is published whether or not the bell rings — matches
    # the principle the (now-removed) client-side version was built on.
    with patch.object(gtn, "_post_to_engine", side_effect=OSError("connection refused")):
        gtn.notify_questionnaire_published(
            admin_team_id="TEAM-AIPO", team_name="AI Program Office", version=1,
            before=[], after=[{"id": "q1", "text": "New"}],
        )  # must not raise
