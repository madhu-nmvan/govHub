"""
Shared FastAPI dependencies: DB session and the local auth stand-in.

The contract (`security: okta_jwt`) requires an Okta-issued JWT validated by
a Lambda Authorizer at API Gateway. None of that exists locally — there is
no Okta tenant, no API Gateway, no Lambda. Per the task brief this build is
LOCAL ONLY. We accept whatever `Authorization: Bearer <token>` header is
sent (the frontend always sends one — see frontend/src/api/client.ts,
default "dev-local-token") without cryptographic verification, and derive a
stable actor string for the audit trail from it. This is a deliberate,
documented simplification, not an oversight.
"""
from __future__ import annotations

from typing import Optional

from fastapi import Header

from govhub.engine import config


def get_actor(authorization: Optional[str] = Header(default=None)) -> str:
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if token:
            return f"submitter:{token[:24]}"
    return config.DEFAULT_ACTOR
