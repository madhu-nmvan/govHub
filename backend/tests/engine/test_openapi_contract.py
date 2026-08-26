"""
`api/openapi.yaml` is the contract; this module is what stops it drifting.

CLAUDE.md's rule is "match api/openapi.yaml before writing a handler, not
after". A test is the only version of that rule which survives contact with a
deadline — it fails the moment a route is added, removed or renamed without
the contract being updated in the same change.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from govhub.core.paths import REPO_ROOT

# Repo-root api/, resolved from the package rather than from this file's
# depth in tests/ — which changed when the suite grew a tests/engine level.
SPEC_PATH = REPO_ROOT / "api" / "openapi.yaml"

# Routes that are deliberately outside the contract.
#   /healthz — local liveness probe, excluded from the schema on purpose.
#   /dev/*   — local test harness standing in for the (separate, out-of-scope)
#              Reviewer flow. See app/routers/dev.py.
EXCLUDED_PREFIXES = ("/healthz", "/dev/")

# Individual operations excluded by exact path — a prefix exclusion doesn't
# fit these because they sit alongside real contracted operations under the
# same path prefix (e.g. everything else under /sessions/{sessionId}/... IS
# in the contract).
#   GET /sessions/{sessionId}/scores — Quality-of-Submission + Risk dials.
#     Internal to this build, same footing as /dev/*: not part of the
#     Submitter surface api/openapi.yaml documents. See
#     app/services/scoring_service.py.
EXCLUDED_OPERATIONS = {("/sessions/{sessionId}/scores", "get")}


@pytest.fixture(scope="module")
def spec() -> dict:
    with open(SPEC_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _implemented_operations() -> set[tuple[str, str]]:
    from govhub.engine.main import app

    out = set()
    for path, item in app.openapi()["paths"].items():
        if path.startswith(EXCLUDED_PREFIXES):
            continue
        for method in item:
            op = (path, method.lower())
            if op in EXCLUDED_OPERATIONS:
                continue
            out.add(op)
    return out


def _spec_operations(spec: dict) -> set[tuple[str, str]]:
    return {
        (path, method.lower())
        for path, item in spec["paths"].items()
        for method in item
        if method.lower() in {"get", "post", "put", "patch", "delete"}
    }


def test_spec_is_valid_openapi_3(spec):
    from openapi_spec_validator import validate

    validate(spec)
    assert spec["openapi"].startswith("3.")


def test_implementation_and_contract_expose_the_same_operations(spec):
    """The Submitter surface. `/reviewer/*` is a separate product surface with
    its own document — see the next test — because a review is not graph
    state and does not belong in a contract whose centrepiece is AgentState."""
    implemented = {op for op in _implemented_operations() if not op[0].startswith("/reviewer")}
    contracted = _spec_operations(spec)

    missing_from_code = contracted - implemented
    missing_from_spec = implemented - contracted
    assert not missing_from_code, f"in openapi.yaml but not implemented: {sorted(missing_from_code)}"
    assert not missing_from_spec, f"implemented but not in openapi.yaml: {sorted(missing_from_spec)}"


def test_reviewer_surface_matches_its_own_contract():
    """Same rule, second document: every /reviewer route is in
    api/reviewer.openapi.yaml and nothing is contracted that is not built."""
    path = SPEC_PATH.parent / "reviewer.openapi.yaml"
    spec = yaml.safe_load(path.read_text())
    contracted = {
        (p, m.lower())
        for p, item in (spec.get("paths") or {}).items()
        for m in item
        if m.lower() in {"get", "post", "put", "patch", "delete"}
    }
    implemented = {op for op in _implemented_operations() if op[0].startswith("/reviewer")}
    assert not contracted - implemented, f"contracted but not built: {sorted(contracted - implemented)}"
    assert not implemented - contracted, f"built but not contracted: {sorted(implemented - contracted)}"


@pytest.mark.parametrize("name", ["openapi.yaml", "reviewer.openapi.yaml"])
def test_every_ref_resolves(name):
    """No `$ref` may point at a component that does not exist.

    The parity tests above compare PATHS, which is why this went unnoticed:
    reviewer.openapi.yaml referenced `#/components/schemas/Sla` and two more
    components while having no `components:` section at all, and every
    operation still lined up perfectly. A dangling ref reads as documentation
    but resolves to nothing — the SLA object, the single most misread thing
    on a reviewer's screen, was formally undescribed.

    openapi_spec_validator is run on the submitter document above but not on
    this one, and it would not have been enough on its own: this check names
    the ref that broke, which is the difference between a fix and a hunt.
    """
    spec = yaml.safe_load((SPEC_PATH.parent / name).read_text())

    refs: list[str] = []

    def walk(node) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "$ref":
                    refs.append(value)
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(spec)
    assert refs, f"{name} declares no $ref at all — has the document been gutted?"

    dangling = []
    for ref in sorted(set(refs)):
        assert ref.startswith("#/"), f"{name}: only local refs are supported, got {ref}"
        target = spec
        for part in ref.lstrip("#/").split("/"):
            target = target.get(part) if isinstance(target, dict) else None
        if target is None:
            dangling.append(ref)
    assert not dangling, f"{name} points at components that do not exist: {dangling}"


def test_sla_contract_matches_what_the_service_returns():
    """The SLA object is assembled as a plain dict in service._sla, so no
    Pydantic model guards it and nothing else would notice a field appearing
    on one side only."""
    from govhub.engine.reviewer import service, states

    spec = yaml.safe_load((SPEC_PATH.parent / "reviewer.openapi.yaml").read_text())
    contracted = set(spec["components"]["schemas"]["Sla"]["properties"])

    row = type(
        "Row",
        (),
        {
            "sla_hours": 360,
            "started_at": None,
            "paused_seconds": 0.0,
            "paused_calendar_seconds": 0.0,
            "paused_since": None,
            "stopped_at": None,
            "clock_applies": 1,
            "state": "in_progress",
        },
    )()
    produced = set(service._sla(row, service._clock(row)))

    assert produced == contracted, (
        f"only in code: {sorted(produced - contracted)}; "
        f"only in contract: {sorted(contracted - produced)}"
    )
    assert states.Clock(sla_hours=360, started_at=None).paused_seconds_total() == 0.0


def test_agent_state_schema_matches_the_pydantic_model(spec):
    """AgentState is the contract's centrepiece — every state-changing
    endpoint returns it, so a field added on one side and not the other is the
    most expensive drift available."""
    from govhub.engine import schemas

    contracted = set(spec["components"]["schemas"]["AgentState"]["properties"])
    implemented = set(schemas.AgentState.model_fields)
    assert contracted == implemented, contracted ^ implemented
    # Every field is required on the wire: a client should never have to guess
    # whether an absent key means "empty" or "not computed".
    assert set(spec["components"]["schemas"]["AgentState"]["required"]) == contracted


@pytest.mark.parametrize(
    "schema_name,model_name",
    [
        ("Answer", "Answer"),
        ("Question", "Question"),
        ("Routing", "Routing"),
        ("Progress", "Progress"),
        ("TeamQuestion", "TeamQuestion"),
        ("SkippedQuestion", "SkippedQuestion"),
        ("TriggeredTeam", "TriggeredTeam"),
        ("SessionView", "SessionView"),
        ("SessionCreated", "SessionCreated"),
        ("ChatResult", "ChatResult"),
        ("DispatchResult", "DispatchResult"),
        ("DocumentUploadResult", "DocumentUploadResult"),
        ("SubmissionStatus", "SubmissionStatus"),
        ("Clarification", "Clarification"),
    ],
)
def test_schema_fields_match_their_models(spec, schema_name, model_name):
    from govhub.engine import schemas

    contracted = set(spec["components"]["schemas"][schema_name]["properties"])
    implemented = set(getattr(schemas, model_name).model_fields)
    assert contracted == implemented, f"{schema_name}: {contracted ^ implemented}"


def test_phase_and_source_vocabularies_match(spec):
    from govhub.engine import schemas
    from typing import get_args

    assert set(spec["components"]["schemas"]["Phase"]["enum"]) == set(get_args(schemas.Phase))
    assert set(spec["components"]["schemas"]["AnswerSource"]["enum"]) == set(get_args(schemas.AnswerSource))
    assert set(spec["components"]["schemas"]["SkipReason"]["enum"]) == set(get_args(schemas.SkipReason))
    assert set(spec["components"]["schemas"]["SessionView"]["properties"]["status"]["enum"]) == set(
        get_args(schemas.SessionStatus)
    )


def test_ai_settings_response_enum_names_every_provider_the_server_can_report(spec):
    """The `provider` field on the settings response is the live provider the
    server actually names — so its enum must include every value ``PROVIDERS``
    does. That includes ``ehap``: an environment-only provider (ADR-0001) is
    still reported by the response when it is what the server has selected."""
    from govhub.engine.ai.settings import PROVIDERS

    contracted = set(spec["components"]["schemas"]["AiSettings"]["properties"]["provider"]["enum"])
    assert contracted == set(PROVIDERS)
    assert "ehap" in contracted, "the response must be able to report EHAP as live"


def test_ai_settings_request_enum_deliberately_omits_ehap(spec):
    """EHAP is set via ``AI_PROVIDER`` in the environment, not via the API
    (ADR-0001). Widening the request enum here would either invite a browser
    to publish ``provider: 'ehap'`` — which the server's env-pin guard already
    refuses (ticket #05) — or, worse, silently accept it and rewrite `.env`.
    The request enum stays as it is; this test pins that asymmetry."""
    body = spec["paths"]["/settings/ai"]["put"]["requestBody"]["content"]["application/json"]["schema"]
    request_enum = set(body["properties"]["provider"]["enum"])
    assert request_enum == {"stub", "azure_openai", "gemini"}
    assert "ehap" not in request_enum


def test_frontend_provider_type_union_matches_the_response_enum(spec):
    """The frontend hand-duplicates the response enum in a TypeScript union.
    Nothing else validates that duplication, so this reads the union out of
    ``frontend/src/features/settings/api.ts`` and asserts the two sides agree.

    If a future change adds a provider to the OpenAPI spec but not to the
    frontend (or the other way round), this test names the drift rather than
    letting a mis-typed response quietly reach the UI as ``any``.
    """
    import re

    src = (REPO_ROOT / "frontend" / "src" / "features" / "settings" / "api.ts").read_text()

    def _union(name: str) -> set[str]:
        match = re.search(rf"export type {re.escape(name)} = ([^;]+);", src)
        assert match, f"cannot find `export type {name} = ...` in api.ts"
        rhs = match.group(1)
        # Resolve the one supported alias (`ProviderInfo["id"]`) by pulling
        # the id property out of the interface literal above it.
        if 'ProviderInfo["id"]' in rhs:
            info = re.search(r"interface ProviderInfo \{[^}]*?\bid:\s*([^;]+);", src, re.S)
            assert info, "cannot find ProviderInfo.id in api.ts"
            rhs = rhs.replace('ProviderInfo["id"]', info.group(1))
        return set(re.findall(r'"([^"]+)"', rhs))

    contracted = set(spec["components"]["schemas"]["AiSettings"]["properties"]["provider"]["enum"])
    assert _union("Provider") == contracted
