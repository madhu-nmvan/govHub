import argparse
import http.client
import json
import mimetypes
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from govhub.core.paths import REPO_ROOT


# The sys.path.insert that used to be here made this file's own directory
# importable, which is how the flat `from service import ...` style worked. The
# modules are a real package now, so the hack is gone rather than repointed.
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"


def load_local_environment(path: Path) -> None:
    """Load ignored server-only development secrets before service imports."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"").strip("'")
        if key and key.replace("_", "").isalnum():
            os.environ.setdefault(key, value)


load_local_environment(REPO_ROOT / ".env")

from govhub.workspace.api.handler import SERVICE, TASKFORCE, authenticated_user, lambda_handler  # noqa: E402
from govhub.workspace.services.admin import ApiError  # noqa: E402


class GovHubHandler(BaseHTTPRequestHandler):
    server_version = "GovHubUnified/1.0"

    def log_message(self, format_string, *args):
        print(f"{self.address_string()} - {format_string % args}")

    def _api_event(self, body: bytes) -> dict:
        parsed = urlsplit(self.path)
        cookie_header = self.headers.get("cookie", "")
        return {
            "version": "2.0",
            "rawPath": parsed.path,
            "rawQueryString": parsed.query,
            "headers": {key.lower(): value for key, value in self.headers.items()},
            "cookies": [cookie_header] if cookie_header else [],
            "requestContext": {"http": {"method": self.command, "path": parsed.path}},
            "body": body.decode("utf-8") if body else None,
            "isBase64Encoded": False,
        }

    def _send_api(self):
        length = int(self.headers.get("content-length", "0"))
        body = self.rfile.read(length) if length else b""
        result = lambda_handler(self._api_event(body), None)
        payload = result.get("body", "").encode("utf-8")
        self.send_response(result["statusCode"])
        for key, value in result.get("headers", {}).items():
            self.send_header(key, value)
        for cookie in result.get("cookies", []):
            self.send_header("set-cookie", cookie)
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_json_error(self, status: int, message: str) -> None:
        payload = json.dumps({"message": message}, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("cache-control", "no-store")
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    @staticmethod
    def _ux_path_is_public(path: str) -> bool:
        """Keep local demo-control routes server-only.

        `/settings/ai` is the one deliberate exception: it's how a signed-in
        user picks Azure OpenAI vs. Gemini and sets the key that backs
        extraction/matching/chat everywhere in the app. The key itself never
        reaches the browser either way — the GET response only ever reports a
        `configured` flag and a masked hint (see `AiSettingsPanel`/`app/routers
        /settings.py`) — so letting this one path through does not weaken the
        boundary the rest of `/settings` and `/admin`/`/dev` still keep.

        `/taskforce` is excluded for a different reason than `/admin`/`/dev`:
        it is not a demo-control route, it is the Task Force Lead's own
        engine surface (backend/src/govhub/engine/routers/taskforce.py), and its handlers
        carry no per-request ownership check of their own — they trust the
        caller to already be role-checked. The Lead's real UI reaches it
        through handler.py's `/api/taskforce/*` relay, which DOES check
        `require_role(user, "taskforce-lead", "domain-lead")` before
        forwarding. This blind, unauthenticated-by-role passthrough must
        never also carry it, or any signed-in submitter session could read
        another team's full assignment/audit detail for any request id just
        by asking for it.
        """
        normalized = "/" + path.split("?", 1)[0].lstrip("/")
        if normalized == "/settings/ai" or normalized.startswith("/settings/ai/"):
            return True
        return not any(
            normalized == prefix or normalized.startswith(f"{prefix}/")
            for prefix in ("/admin", "/dev", "/settings", "/taskforce")
        )

    @staticmethod
    def _public_ux_payload(target_path: str, payload: bytes, content_type: str) -> bytes:
        """Remove engine-only identity fields before a JSON response leaves the relay."""
        if "application/json" not in content_type.lower() or not payload:
            return payload
        try:
            value = json.loads(payload)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return payload
        if target_path.split("?", 1)[0] == "/reviewer/accounts" and isinstance(value, dict):
            value = {"rejectionReasons": value.get("rejectionReasons", [])}

        def clean(item):
            if isinstance(item, dict):
                return {
                    key: clean(child)
                    for key, child in item.items()
                    if key not in {"actorId", "askedBy", "claimedBy", "decidedBy"}
                }
            if isinstance(item, list):
                return [clean(child) for child in item]
            return item

        return json.dumps(clean(value), separators=(",", ":")).encode("utf-8")

    def _send_ux_api(self) -> None:
        """Authenticate once, then relay UXFile engine traffic server-to-server.

        The browser sends only the HttpOnly GovHub session cookie. The UX
        engine's local actor headers stay behind this boundary and can later be
        replaced by service credentials without rebuilding the frontend.
        """
        length = int(self.headers.get("content-length", "0"))
        body = self.rfile.read(length) if length else b""
        try:
            event = self._api_event(b"")
            actor_id = SERVICE.ux_actor_id(authenticated_user(event))
        except ApiError as error:
            self._send_json_error(error.status, str(error))
            return

        base = urlsplit(os.getenv("GOVHUB_UX_ENGINE_URL", "http://127.0.0.1:8000"))
        incoming = urlsplit(self.path)
        suffix = incoming.path.removeprefix("/api/ux") or "/"
        if not self._ux_path_is_public(suffix):
            self._send_json_error(404, "Not found")
            return
        target_path = f"{base.path.rstrip('/')}{suffix}"
        if incoming.query:
            target_path = f"{target_path}?{incoming.query}"
        connection_type = http.client.HTTPSConnection if base.scheme == "https" else http.client.HTTPConnection
        connection = connection_type(
            base.hostname or "127.0.0.1",
            base.port,
            timeout=float(os.getenv("GOVHUB_UX_ENGINE_TIMEOUT_SECONDS", "300")),
        )
        request_headers = {
            "accept": self.headers.get("accept", "application/json"),
            "authorization": f"Bearer {actor_id.split(':', 1)[-1]}",
            "x-govhub-actor": actor_id,
        }
        if self.headers.get("content-type"):
            request_headers["content-type"] = self.headers["content-type"]
        try:
            connection.request(self.command, target_path, body=body or None, headers=request_headers)
            upstream = connection.getresponse()
            payload = upstream.read()
            content_type = upstream.getheader("content-type") or "application/octet-stream"
            payload = self._public_ux_payload(target_path, payload, content_type)
            self.send_response(upstream.status)
            for header in ("cache-control", "content-disposition"):
                value = upstream.getheader(header)
                if value:
                    self.send_header(header, value)
            self.send_header("content-type", content_type)
            self.send_header("x-content-type-options", "nosniff")
            self.send_header("content-length", str(len(payload)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)
        except (OSError, http.client.HTTPException):
            # Do not reflect upstream hostnames, ports or socket errors into a
            # browser-visible response. The fixed message is enough for the UI.
            self._send_json_error(502, "UX engine unavailable")
        finally:
            connection.close()

    def _send_static(self, head_only: bool = False):
        parsed = urlsplit(self.path)
        relative = parsed.path.lstrip("/")
        candidate = (FRONTEND_DIST / relative).resolve() if relative else FRONTEND_DIST / "index.html"
        if not str(candidate).startswith(str(FRONTEND_DIST.resolve())) or not candidate.is_file():
            candidate = FRONTEND_DIST / "index.html"
        if not candidate.is_file():
            payload = b"GovHub frontend has not been built. Run npm install and npm run build in demo/reviewer."
            self.send_response(503)
            self.send_header("content-type", "text/plain; charset=utf-8")
            self.send_header("content-length", str(len(payload)))
            self.end_headers()
            if not head_only:
                self.wfile.write(payload)
            return
        payload = candidate.read_bytes()
        content_type, _ = mimetypes.guess_type(candidate.name)
        self.send_response(200)
        self.send_header("content-type", content_type or "application/octet-stream")
        self.send_header("cache-control", "no-store")
        self.send_header("x-content-type-options", "nosniff")
        self.send_header("x-frame-options", "DENY")
        self.send_header("referrer-policy", "no-referrer")
        self.send_header("permissions-policy", "camera=(), geolocation=(), microphone=()")
        self.send_header(
            "content-security-policy",
            "default-src 'self'; base-uri 'self'; connect-src 'self' ws:; "
            "font-src 'self' data:; frame-ancestors 'none'; img-src 'self' data:; "
            "object-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'",
        )
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        if not head_only:
            self.wfile.write(payload)

    def do_GET(self):
        if self.path.startswith("/api/ux/"):
            self._send_ux_api()
        else:
            self._send_api() if self.path.startswith("/api/") else self._send_static()

    def do_POST(self):
        self._send_ux_api() if self.path.startswith("/api/ux/") else (
            self._send_api() if self.path.startswith("/api/") else self.send_error(405)
        )

    def do_PUT(self):
        self._send_ux_api() if self.path.startswith("/api/ux/") else (
            self._send_api() if self.path.startswith("/api/") else self.send_error(405)
        )

    def do_DELETE(self):
        self._send_ux_api() if self.path.startswith("/api/ux/") else self.send_error(405)

    def do_HEAD(self):
        self._send_static(head_only=True) if not self.path.startswith("/api/") else self.send_error(405)


def main():
    parser = argparse.ArgumentParser(description="Run the integrated GovHub Lambda API and React bundle locally.")
    parser.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "4175")))
    parser.add_argument("--reset", action="store_true")
    arguments = parser.parse_args()
    if arguments.reset:
        if os.getenv("GOVHUB_STORE", "postgres").lower() == "postgres":
            parser.error(
                "--reset is only available with GOVHUB_STORE=local; reseed native PostgreSQL with "
                "`.venv/bin/python seed_postgres.py`"
            )
        SERVICE.seed(force=True)
        TASKFORCE.seed()
        print("GovHub integrated demo data reset")
    server = ThreadingHTTPServer((arguments.host, arguments.port), GovHubHandler)
    print(f"GovHub integrated demo: http://{arguments.host}:{arguments.port}/")
    print(f"Health: http://{arguments.host}:{arguments.port}/api/health")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
