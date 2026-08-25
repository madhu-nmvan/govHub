import json
import os
import tempfile
import threading
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterable
from govhub.core.config import postgres_url
from govhub.core.paths import LOCAL_TABLE_PATH


class ConditionalWriteError(RuntimeError):
    pass


class LocalDynamoTable:
    """File-backed DynamoDB-shaped table used only by the local demo server."""

    def __init__(self, path: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        if not self.path.exists():
            self._write({"items": []})

    def _read(self) -> dict[str, Any]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return {"items": []}

    def _write(self, payload: dict[str, Any]) -> None:
        handle, temporary = tempfile.mkstemp(prefix="govhub-table-", suffix=".json", dir=self.path.parent)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, indent=2, sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    @contextmanager
    def transaction(self):
        with self._lock:
            yield self

    def reset(self) -> None:
        with self._lock:
            self._write({"items": []})

    def all_items(self) -> list[dict[str, Any]]:
        with self._lock:
            return deepcopy(self._read()["items"])

    def get(self, pk: str, sk: str) -> dict[str, Any] | None:
        with self._lock:
            return next((deepcopy(item) for item in self._read()["items"] if item["PK"] == pk and item["SK"] == sk), None)

    def put(self, item: dict[str, Any], *, if_absent: bool = False) -> dict[str, Any]:
        if "PK" not in item or "SK" not in item:
            raise ValueError("Dynamo items require PK and SK")
        with self._lock:
            payload = self._read()
            index = next((index for index, current in enumerate(payload["items"]) if current["PK"] == item["PK"] and current["SK"] == item["SK"]), None)
            if index is not None and if_absent:
                raise ConditionalWriteError(f"Item already exists: {item['PK']} / {item['SK']}")
            if index is None:
                payload["items"].append(deepcopy(item))
            else:
                payload["items"][index] = deepcopy(item)
            self._write(payload)
        return deepcopy(item)

    def delete(self, pk: str, sk: str) -> bool:
        with self._lock:
            payload = self._read()
            original = len(payload["items"])
            payload["items"] = [item for item in payload["items"] if not (item["PK"] == pk and item["SK"] == sk)]
            if len(payload["items"]) != original:
                self._write(payload)
                return True
            return False

    def query(self, pk: str, *, begins_with: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            rows = [item for item in self._read()["items"] if item["PK"] == pk and (begins_with is None or item["SK"].startswith(begins_with))]
            return deepcopy(sorted(rows, key=lambda item: item["SK"]))

    def find(self, **conditions: Any) -> list[dict[str, Any]]:
        with self._lock:
            return deepcopy([
                item for item in self._read()["items"]
                if all(item.get(key) == value for key, value in conditions.items())
            ])

    def batch_put(self, items: Iterable[dict[str, Any]]) -> None:
        incoming = [deepcopy(item) for item in items]
        if not incoming:
            return
        if any("PK" not in item or "SK" not in item for item in incoming):
            raise ValueError("Dynamo items require PK and SK")
        with self._lock:
            payload = self._read()
            indexed = {(item["PK"], item["SK"]): item for item in payload["items"]}
            for item in incoming:
                indexed[(item["PK"], item["SK"])] = item
            payload["items"] = list(indexed.values())
            self._write(payload)


class PostgresTable:
    """PostgreSQL repository for the integrated demo.

    The service layer still works with the established PK/SK item contract so
    every persona shares the same records, while PostgreSQL supplies durable
    transactions, JSONB querying, and one real system of record.
    """

    def __init__(self, database_url: str):
        try:
            import psycopg
        except ImportError as error:
            raise RuntimeError(
                "PostgreSQL support is required. Install demo/backend/requirements.txt."
            ) from error
        self.psycopg = psycopg
        self.database_url = database_url
        self._local = threading.local()
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        with self.psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS govhub_users (
                    username text PRIMARY KEY,
                    name text NOT NULL,
                    password text NOT NULL,
                    role text NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS govhub_items (
                    pk text NOT NULL,
                    sk text NOT NULL,
                    entity_type text NOT NULL,
                    payload jsonb NOT NULL,
                    updated_at timestamptz NOT NULL DEFAULT now(),
                    PRIMARY KEY (pk, sk)
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS govhub_items_entity_type_idx ON govhub_items (entity_type)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS govhub_items_payload_idx ON govhub_items USING gin (payload)"
            )
            connection.execute(
                """
                INSERT INTO govhub_users (username, name, password, role)
                SELECT
                    payload ->> 'username',
                    COALESCE(payload ->> 'name', payload ->> 'display_name', payload ->> 'username'),
                    COALESCE(payload ->> 'password', payload ->> 'password_hash'),
                    payload ->> 'role'
                FROM govhub_items
                WHERE entity_type = 'USER'
                  AND payload ->> 'username' IS NOT NULL
                  AND COALESCE(payload ->> 'password', payload ->> 'password_hash') IS NOT NULL
                ON CONFLICT (username) DO NOTHING
                """
            )
            connection.execute("DELETE FROM govhub_items WHERE entity_type = 'USER'")

    @staticmethod
    def _user_item(username: str, name: str, password: str, role: str) -> dict[str, Any]:
        return {
            "PK": f"USERNAME#{username}",
            "SK": "PROFILE",
            "entity_type": "USER",
            "username": username,
            "name": name,
            "password": password,
            "role": role,
        }

    @contextmanager
    def _connection(self):
        current = getattr(self._local, "connection", None)
        if current is not None:
            yield current
            return
        with self.psycopg.connect(self.database_url, autocommit=True) as connection:
            yield connection

    @contextmanager
    def transaction(self):
        current = getattr(self._local, "connection", None)
        if current is not None:
            yield self
            return
        with self.psycopg.connect(self.database_url) as connection:
            self._local.connection = connection
            try:
                yield self
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                del self._local.connection

    def reset(self) -> None:
        with self._connection() as connection:
            connection.execute("TRUNCATE TABLE govhub_items, govhub_users")

    def all_items(self) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT payload FROM govhub_items ORDER BY pk, sk"
            ).fetchall()
            users = connection.execute(
                "SELECT username, name, password, role FROM govhub_users ORDER BY username"
            ).fetchall()
        return [deepcopy(row[0]) for row in rows] + [self._user_item(*row) for row in users]

    def get(self, pk: str, sk: str) -> dict[str, Any] | None:
        if pk.startswith("USERNAME#") and sk == "PROFILE":
            username = pk.removeprefix("USERNAME#")
            with self._connection() as connection:
                row = connection.execute(
                    "SELECT username, name, password, role FROM govhub_users WHERE username = %s",
                    (username,),
                ).fetchone()
            return self._user_item(*row) if row else None
        with self._connection() as connection:
            row = connection.execute(
                "SELECT payload FROM govhub_items WHERE pk = %s AND sk = %s",
                (pk, sk),
            ).fetchone()
        return deepcopy(row[0]) if row else None

    def put(self, item: dict[str, Any], *, if_absent: bool = False) -> dict[str, Any]:
        if "PK" not in item or "SK" not in item:
            raise ValueError("GovHub items require PK and SK")
        if item.get("entity_type") == "USER":
            username = item["username"]
            parameters = (username, item["name"], item["password"], item["role"])
            statement = (
                "INSERT INTO govhub_users (username, name, password, role) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (username) DO NOTHING"
                if if_absent
                else
                "INSERT INTO govhub_users (username, name, password, role) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (username) DO UPDATE SET name = EXCLUDED.name, "
                "password = EXCLUDED.password, role = EXCLUDED.role"
            )
            with self._connection() as connection:
                cursor = connection.execute(statement, parameters)
                if if_absent and cursor.rowcount == 0:
                    raise ConditionalWriteError(f"User already exists: {username}")
            return deepcopy(item)
        from psycopg.types.json import Jsonb

        statement = (
            "INSERT INTO govhub_items (pk, sk, entity_type, payload) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (pk, sk) DO NOTHING"
            if if_absent
            else
            "INSERT INTO govhub_items (pk, sk, entity_type, payload) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (pk, sk) DO UPDATE SET entity_type = EXCLUDED.entity_type, "
            "payload = EXCLUDED.payload, updated_at = now()"
        )
        with self._connection() as connection:
            cursor = connection.execute(
                statement,
                (item["PK"], item["SK"], item.get("entity_type", "UNKNOWN"), Jsonb(item)),
            )
            if if_absent and cursor.rowcount == 0:
                raise ConditionalWriteError(f"Item already exists: {item['PK']} / {item['SK']}")
        return deepcopy(item)

    def delete(self, pk: str, sk: str) -> bool:
        if pk.startswith("USERNAME#") and sk == "PROFILE":
            username = pk.removeprefix("USERNAME#")
            with self._connection() as connection:
                cursor = connection.execute("DELETE FROM govhub_users WHERE username = %s", (username,))
            return cursor.rowcount > 0
        with self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM govhub_items WHERE pk = %s AND sk = %s",
                (pk, sk),
            )
        return cursor.rowcount > 0

    def query(self, pk: str, *, begins_with: str | None = None) -> list[dict[str, Any]]:
        if pk.startswith("USERNAME#"):
            item = self.get(pk, "PROFILE")
            return [item] if item and (begins_with is None or "PROFILE".startswith(begins_with)) else []
        parameters: list[Any] = [pk]
        statement = "SELECT payload FROM govhub_items WHERE pk = %s"
        if begins_with is not None:
            statement += " AND sk LIKE %s"
            parameters.append(f"{begins_with}%")
        statement += " ORDER BY sk"
        with self._connection() as connection:
            rows = connection.execute(statement, parameters).fetchall()
        return [deepcopy(row[0]) for row in rows]

    def find(self, **conditions: Any) -> list[dict[str, Any]]:
        if conditions.get("entity_type") == "USER":
            with self._connection() as connection:
                rows = connection.execute(
                    "SELECT username, name, password, role FROM govhub_users ORDER BY username"
                ).fetchall()
            users = [self._user_item(*row) for row in rows]
            remaining = {key: value for key, value in conditions.items() if key != "entity_type"}
            return deepcopy([user for user in users if all(user.get(key) == value for key, value in remaining.items())])
        from psycopg.types.json import Jsonb

        with self._connection() as connection:
            rows = connection.execute(
                "SELECT payload FROM govhub_items WHERE payload @> %s ORDER BY pk, sk",
                (Jsonb(conditions),),
            ).fetchall()
        return [deepcopy(row[0]) for row in rows]

    def batch_put(self, items: Iterable[dict[str, Any]]) -> None:
        with self.transaction():
            for item in items:
                self.put(item)


def create_table() -> LocalDynamoTable | PostgresTable:
    backend = os.getenv("GOVHUB_STORE", "postgres").lower()
    if backend == "postgres":
        # Accepts SUBMITTER_DATABASE_URL too: one database, two historical
        # names for the setting that points at it. See govhub.core.config.
        database_url = postgres_url()
        return PostgresTable(database_url)
    if backend != "local":
        raise RuntimeError(f"Unsupported GOVHUB_STORE: {backend}")
    # Runtime data, not a package resource: it belongs beside .env and uploads
    # at the service root, not inside the installed package.
    local_path = os.getenv("GOVHUB_LOCAL_TABLE", str(LOCAL_TABLE_PATH))
    return LocalDynamoTable(local_path)
