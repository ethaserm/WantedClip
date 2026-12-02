"""A small stand-in for Supabase's web service (sign-up, sign-in, refresh, and the /rest/v1/rpc/ calls) that runs the real supabase/schema.sql in a real PostgreSQL,
so the app's account code is tested against the actual database rules. It knows the exact names and types of every function's arguments: an app that sends a
wrong name or type gets an error here, as it would from Supabase."""
from __future__ import annotations

import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pgsupabase as pg

psycopg = pg.psycopg                                               # None on a computer without it (the tests that need it are skipped there)

KEY = "anon-public-key-for-tests"
ARGS = {                                                       # function -> (argument name, SQL type) in order
    "wc_check_in": [("p_device", "text"), ("p_version", "text"), ("p_status", "jsonb"), ("p_projects", "integer"), ("p_clips", "integer"), ("p_consent", "boolean")],
    "wc_delete_me": [],
    "wc_admin_users": [("p_search", "text")],
    "wc_admin_summary": [],
    "wc_admin_set_disabled": [("p_user", "uuid"), ("p_disabled", "boolean"), ("p_reason", "text")],
    "wc_admin_set_limit": [("p_user", "uuid"), ("p_limit", "integer")],
    "wc_admin_reset_device": [("p_user", "uuid")],
}


class FakeSupabase:
    def __init__(self, conn) -> None:
        self.conn = conn
        self.lock = threading.Lock()
        self.passwords: dict[str, str] = {}
        self.tokens: dict[str, str] = {}                       # access or refresh token -> user id
        self.expires_in = 3600
        self.calls: list[str] = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _reply(self, code: int, body) -> None:
                raw = b"" if body is None and code == 204 else json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                owner.calls.append(self.path)
                if self.headers.get("apikey") != KEY:
                    return self._reply(401, {"message": "No API key found in request"})
                code, out = owner.handle(self.path, body, (self.headers.get("Authorization") or "")[7:])
                self._reply(code, out)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()

    # ------------------------------------------------------------------ the auth part
    def _session(self, uid: str, email: str) -> dict:
        a, r = "acc-" + uuid.uuid4().hex, "ref-" + uuid.uuid4().hex
        self.tokens[a] = self.tokens[r] = uid
        return {"access_token": a, "refresh_token": r, "expires_in": self.expires_in, "user": {"id": uid, "email": email}}

    def revoke(self, uid: str) -> None:
        self.tokens = {t: u for t, u in self.tokens.items() if u != uid}

    def handle(self, path: str, body: dict, bearer: str):
        with self.lock:
            if path == "/auth/v1/signup":
                email = body.get("email", "")
                if email in self.passwords:
                    return 422, {"code": 422, "msg": "User already registered"}
                self.passwords[email] = body.get("password", "")
                uid = str(self.conn.execute("insert into auth.users (email) values (%s) returning id", (email,)).fetchone()[0])
                return 200, self._session(uid, email)
            if path.startswith("/auth/v1/token?grant_type=password"):
                email = body.get("email", "")
                if self.passwords.get(email) != body.get("password") or not body.get("password"):
                    return 400, {"error": "invalid_grant", "error_description": "Invalid login credentials"}
                uid = str(self.conn.execute("select id from auth.users where email = %s", (email,)).fetchone()[0])
                return 200, self._session(uid, email)
            if path.startswith("/auth/v1/token?grant_type=refresh_token"):
                uid = self.tokens.get(body.get("refresh_token", ""))
                if not uid:
                    return 400, {"error": "invalid_grant", "error_description": "Invalid Refresh Token"}
                email = self.conn.execute("select email from auth.users where id = %s", (uid,)).fetchone()[0]
                return 200, self._session(uid, email)
            if path == "/auth/v1/logout":
                self.revoke(self.tokens.get(bearer, ""))
                return 204, None
            if path.startswith("/rest/v1/rpc/"):
                return self._rpc(path.rsplit("/", 1)[1], body, bearer)
        return 404, {"message": "not found"}

    # ------------------------------------------------------------------ the database part
    def _rpc(self, fn: str, body: dict, bearer: str):
        if fn not in ARGS:
            return 404, {"message": f"function {fn} not found"}
        spec = ARGS[fn]
        names = [n for n, _ in spec]
        extra = set(body) - set(names)
        missing = [n for n in names if n not in body and not (fn == "wc_admin_users" and n == "p_search")]
        if extra or missing:
            return 404, {"code": "PGRST202", "message": f"no function {fn} with these arguments: extra {sorted(extra)} missing {missing}"}
        uid = self.tokens.get(bearer)
        role = "authenticated" if uid else "anon"
        used = [(n, t) for n, t in spec if n in body]
        call = f"select public.{fn}(" + ", ".join(f"{n} => %s::{t}" for n, t in used) + ")"
        params = [json.dumps(body[n]) if t == "jsonb" else body[n] for n, t in used]
        try:
            with pg.acting_as(self.conn, uid, role=role):
                row = self.conn.execute(call, params).fetchone()
        except psycopg.errors.InsufficientPrivilege as e:
            return 403, {"code": "42501", "message": str(e).splitlines()[0]}
        except psycopg.Error as e:
            return 400, {"code": e.sqlstate or "", "message": str(e).splitlines()[0]}
        value = row[0] if row else None
        return (204, None) if value is None and fn in ("wc_delete_me", "wc_admin_set_disabled", "wc_admin_set_limit", "wc_admin_reset_device") else (200, value)
