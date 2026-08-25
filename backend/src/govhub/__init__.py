"""GovHub backend.

One installable package, two deployable services:

    govhub.engine     submitter/reviewer engine (FastAPI, :8000)
    govhub.workspace  task force / admin service + relay (:4176, Lambda)

They share `govhub.core` (config, database, security) and `govhub.domain`
(models, schemas, teams, routing). The dependency direction is one-way —
engine/workspace -> domain -> core — so the two services can never grow an
import back into each other.
"""
