"""Load the integrated GovHub demo records into a native PostgreSQL server."""

import json
import os
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb
from govhub.workspace.services.admin import DEMO_USER_IDS
from govhub.core.paths import LOCAL_TABLE_PATH, MIGRATIONS_DIR


# reporting_data ships with this package; the local table and the SQL
# migrations do not — see govhub.core.paths.
BASE_DIR = Path(__file__).resolve().parent
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://govhub:govhub@localhost:5432/gov_hub"
)
REPORTING_DATA_DIR = BASE_DIR / "reporting_data"
DEMO_NAMES = {
    "submitter": "Demo Sub",
    "demorev": "Demo Rev",
    "demodec": "Demo Dec",
    "Carol Haupt": "Carol Haupt",
    "demoadmin": "Demo Admin",
    "Jennifer Hartman": "Demo TFL 2",
    "Lysa Rowe": "Lysa Rowe",
}


def reporting_items() -> list[dict]:
    """Load the supplied reporting mart without changing workflow records."""
    requests = json.loads((REPORTING_DATA_DIR / "requests.json").read_text(encoding="utf-8"))
    activations = json.loads((REPORTING_DATA_DIR / "team_activations.json").read_text(encoding="utf-8"))
    items = [
        {
            **request,
            "PK": f"REPORTING#REQUEST#{request['request_id']}",
            "SK": "META",
            "entity_type": "REPORTING_REQUEST",
        }
        for request in requests
    ]
    items.extend({
        **activation,
        "PK": f"REPORTING#REQUEST#{activation['request_id']}",
        "SK": f"TEAM#{index:04d}",
        "entity_type": "REPORTING_TEAM_ACTIVATION",
    } for index, activation in enumerate(activations, 1))
    return items


def main() -> None:
    source = json.loads(LOCAL_TABLE_PATH.read_text(encoding="utf-8"))
    users = [item for item in source.get("items", []) if item.get("entity_type") == "USER"]
    items = [item for item in source.get("items", []) if item.get("entity_type") not in {"SESSION", "USER"}]
    reporting = reporting_items()
    items.extend(reporting)
    names_by_user_id = {
        DEMO_USER_IDS[username]: DEMO_NAMES.get(username, item.get("name") or item.get("display_name") or username)
        for item in users
        if (username := item.get("username")) in DEMO_USER_IDS
    }
    for item in items:
        if item.get("entity_type") == "TFL_ASSIGNMENT_GROUP":
            item.pop("lead_name", None)
        assigned_user_id = item.get("assigned_taskforce_lead_user_id")
        if assigned_user_id in names_by_user_id:
            item["assigned_taskforce_lead_name"] = names_by_user_id[assigned_user_id]
    with psycopg.connect(DATABASE_URL) as connection:
        connection.execute((MIGRATIONS_DIR / "001_schema.sql").read_text(encoding="utf-8"))
        connection.execute("DELETE FROM govhub_items WHERE entity_type IN ('REPORTING_REQUEST', 'REPORTING_TEAM_ACTIVATION')")
        with connection.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO govhub_users (username, name, password, role)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (username) DO UPDATE
                SET name = EXCLUDED.name,
                    password = EXCLUDED.password,
                    role = EXCLUDED.role
                """,
                [
                    (
                        item["username"],
                        DEMO_NAMES.get(item["username"], item.get("name") or item.get("display_name") or item["username"]),
                        item.get("password") or item["password_hash"],
                        item["role"],
                    )
                    for item in users
                ],
            )
            cursor.executemany(
                """
                INSERT INTO govhub_items (pk, sk, entity_type, payload)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (pk, sk) DO UPDATE
                SET entity_type = EXCLUDED.entity_type,
                    payload = EXCLUDED.payload,
                    updated_at = now()
                """,
                [
                    (item["PK"], item["SK"], item["entity_type"], Jsonb(item))
                    for item in items
                ],
            )
        connection.execute((MIGRATIONS_DIR / "002_seed.sql").read_text(encoding="utf-8"))
        connection.execute("DELETE FROM govhub_items WHERE entity_type = 'USER'")
        connection.commit()
        count = connection.execute("SELECT count(*) FROM govhub_items").fetchone()[0]
        user_count = connection.execute("SELECT count(*) FROM govhub_users").fetchone()[0]
        team_answers = connection.execute("SELECT count(*) FROM govhub_items WHERE entity_type = 'TEAM_ANSWER'").fetchone()[0]
    print(f"Seeded {count} GovHub records in native PostgreSQL ({user_count} users, {team_answers} team answers, {len(reporting)} reporting rows).")


if __name__ == "__main__":
    main()
