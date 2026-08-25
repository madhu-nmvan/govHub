"""Read-only smoke test for the integrated server and native PostgreSQL data."""

import json
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen


BASE_URL = "http://127.0.0.1:4175"


def read_json(opener, path: str, method: str = "GET", payload=None):
    body = None if payload is None else json.dumps(payload).encode()
    request = Request(
        f"{BASE_URL}{path}",
        data=body,
        method=method,
        headers={"content-type": "application/json"} if body else {},
    )
    with opener.open(request) as response:
        return json.load(response)


def main() -> None:
    with urlopen(f"{BASE_URL}/api/health") as response:
        health = json.load(response)
    assert health["store"] == "postgres", health

    accounts = {
        "submitter": "submitter",
        "demorev": "reviewer",
        "demodec": "reviewer",
        "Carol Haupt": "taskforce",
        "Jennifer Hartman": "taskforce",
        "Lysa Rowe": "taskforce",
        "demoadmin": "admin",
    }
    assistant_labels = {username: "GovAI" for username in accounts}
    sessions = {}
    for username, expected_workspace in accounts.items():
        opener = build_opener(HTTPCookieProcessor(CookieJar()))
        login = read_json(opener, "/api/auth/login", "POST", {"username": username, "password": username})
        dashboard = read_json(opener, "/api/dashboard")
        assert login["user"]["workspaceId"] == expected_workspace
        assert [workspace["id"] for workspace in dashboard["workspaces"]] == [expected_workspace]
        assistant_context = read_json(opener, "/api/assistant/context")
        assistant_reply = read_json(opener, "/api/assistant", "POST", {"message": "Summarize what I can access"})
        assert assistant_context["label"] == assistant_labels[username]
        assert assistant_reply["reply"]
        sessions[username] = opener

    role_reports = {
        "submitter": [
            ("Where is my request right now, and who is it waiting on?", "submitter_request_position"),
            ("Is anything waiting on me across my requests?", "submitter_actions"),
            ("When will my request be done?", "submitter_completion_forecast"),
        ],
        "demorev": [
            ("What is due for my team this week, and what is already overdue?", "reviewer_due_work"),
            ("For each open request in our queue, how much of our SLA have we used?", "reviewer_sla_utilization"),
            ("Last month, how much time did requests spend with our team versus waiting on submitters?", "reviewer_holder_time"),
        ],
        "demoadmin": [
            ("Show open inventory by state and aging bucket.", "admin_inventory_aging"),
            ("How is average completion time trending this year, split by who held the time: submitters, teams, TF Lead?", "admin_completion_attribution"),
            ("Submissions versus closures by month, and which teams are meeting their SLAs on days they actually held requests?", "admin_flow_and_sla"),
        ],
    }
    for username, prompts in role_reports.items():
        for prompt, expected_report in prompts:
            answer = read_json(sessions[username], "/api/assistant", "POST", {"message": prompt})
            artifact = next(block["artifact"] for block in answer["blocks"] if block["type"] == "chart")
            assert artifact["schemaVersion"] == 2, answer
            assert artifact["reportType"] == expected_report, answer
            assert artifact["kpis"] and artifact["table"]["columns"], answer

    taskforce = sessions["Carol Haupt"]
    portfolio = read_json(taskforce, "/api/taskforce/portfolio")["items"]
    assert portfolio
    detail = read_json(taskforce, f"/api/taskforce/requests/{portfolio[0]['id']}")
    assert detail["teams"]
    assert all(team["questions"] for team in detail["teams"])
    configuration = read_json(taskforce, "/api/taskforce/configuration")
    assert configuration["terminology"]["request_clock"] == "Request-level clock"
    for prompt, expected_type in (
        ("Show open requests by team as a bar chart", "bar"),
        ("Show requests by risk as a pie chart", "donut"),
        ("Show request volume trend as a line chart", "line"),
    ):
        answer = read_json(taskforce, "/api/taskforce/assistant", "POST", {"message": prompt})
        artifact = next(block["artifact"] for block in answer["blocks"] if block["type"] == "chart")
        assert artifact["chartType"] == expected_type, answer
    for prompt, expected_report in (
        ("Show my overdue requests, days overdue, and whose bucket each is sitting in right now.", "taskforce_overdue_holders"),
        ("Which requests have only one team left to approve?", "taskforce_one_approval_left"),
        ("Which teams are the bottleneck right now?", "taskforce_bottlenecks"),
    ):
        answer = read_json(taskforce, "/api/taskforce/assistant", "POST", {"message": prompt})
        artifact = next(block["artifact"] for block in answer["blocks"] if block["type"] == "chart")
        assert artifact["reportType"] == expected_report, answer
        assert artifact["kpis"] and artifact["table"]["columns"], answer
        assert artifact["query"] == prompt and artifact["pinKey"], answer
        assert artifact["generatedAt"] and artifact["source"] == {
            "metric": artifact["source"]["metric"],
            "scope": "assigned_portfolio",
            "system": "PostgreSQL",
        }, answer
        if expected_report == "taskforce_overdue_holders":
            assert all(row["requestId"] and row["daysOverdue"] > 0 and row["holder"] for row in artifact["table"]["rows"]), answer
        if expected_report == "taskforce_one_approval_left":
            assert all(row["remainingTeam"] and 0 <= row["progress"] <= 100 for row in artifact["table"]["rows"]), answer
        if expected_report == "taskforce_bottlenecks":
            assert all(row["team"] and row["openTasks"] >= 0 for row in artifact["table"]["rows"]), answer

    first_live = read_json(taskforce, "/api/taskforce/assistant", "POST", {
        "message": "Which teams are the bottleneck right now?"
    })["blocks"][0]["artifact"]
    second_live = read_json(taskforce, "/api/taskforce/assistant", "POST", {
        "message": "Which teams are the bottleneck right now?"
    })["blocks"][0]["artifact"]
    assert first_live["artifactId"] != second_live["artifactId"]
    assert first_live["generatedAt"] != second_live["generatedAt"]
    assert first_live["pinKey"] == second_live["pinKey"]

    answer = read_json(taskforce, "/api/taskforce/assistant", "POST", {
        "message": "Which teams are the bottleneck right now? Show it as a donut chart."
    })
    artifact = next(block["artifact"] for block in answer["blocks"] if block["type"] == "chart")
    assert artifact["reportType"] == "taskforce_bottlenecks", answer
    assert artifact["chartType"] == "donut" and artifact["table"]["rows"], answer

    try:
        read_json(sessions["submitter"], "/api/taskforce/portfolio")
    except HTTPError as error:
        assert error.code == 403
    else:
        raise AssertionError("Submitter unexpectedly accessed the Task Force API")

    try:
        read_json(sessions["demoadmin"], "/api/taskforce/portfolio")
    except HTTPError as error:
        assert error.code == 403
    else:
        raise AssertionError("Administrator unexpectedly accessed the Task Force persona API")

    print(
        "Verified native PostgreSQL runtime: "
        f"{len(accounts)} users, one workspace each, {len(portfolio)} lead requests, "
        "team answers, role-scoped chat, persona enforcement, and twelve rich default reports."
    )


if __name__ == "__main__":
    main()
