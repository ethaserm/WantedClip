"""A throwaway real PostgreSQL that looks like Supabase (the auth.users table, auth.uid(), the anon / authenticated roles and Supabase's habit of giving every
new table to everyone), used to test supabase/schema.sql for real. Tests that need it are skipped when there is no PostgreSQL on the computer."""
from __future__ import annotations

import glob
import os
import shutil
import socket
import subprocess
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

try:
    import psycopg
except ImportError:  # pragma: no cover
    psycopg = None

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "supabase" / "schema.sql"

STUB = """
create schema if not exists auth;
create table if not exists auth.users (id uuid primary key default gen_random_uuid(), email text, created_at timestamptz default now());
create or replace function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
grant usage on schema public, auth to anon, authenticated;
alter default privileges in schema public grant all on tables to anon, authenticated;
alter default privileges in schema public grant all on sequences to anon, authenticated;
alter default privileges in schema public grant execute on functions to anon, authenticated;
"""


def _bin_dir() -> Path | None:
    found = shutil.which("initdb")
    if found:
        return Path(found).parent
    hits = sorted(glob.glob("/usr/lib/postgresql/*/bin/initdb"))
    return Path(hits[-1]).parent if hits else None


class Cluster:
    def __init__(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="wc_pg_"))
        self.port = 0
        self.bin = _bin_dir()
        self.root = hasattr(os, "geteuid") and os.geteuid() == 0

    def _run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        cmd = [*args]
        if self.root:
            cmd = ["runuser", "-u", "postgres", "--", *cmd]
        return subprocess.run(cmd, capture_output=True, text=True, check=check)

    def start(self) -> None:
        if self.root:
            shutil.chown(self.dir, "postgres", "postgres")
            self.dir.chmod(0o755)
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        self.port = s.getsockname()[1]
        s.close()
        self._run(str(self.bin / "initdb"), "-D", str(self.dir / "data"), "-A", "trust", "-U", "postgres")
        self._run(str(self.bin / "pg_ctl"), "-D", str(self.dir / "data"), "-o", f"-p {self.port} -k {self.dir} -c listen_addresses=127.0.0.1", "-l", str(self.dir / "log"), "-w", "start")
        with self.connect("postgres") as c:
            c.execute("create role anon nologin")
            c.execute("create role authenticated nologin")
            c.execute("create role service_role nologin bypassrls")

    def connect(self, db: str):
        return psycopg.connect(host="127.0.0.1", port=self.port, user="postgres", dbname=db, autocommit=True)

    def stop(self) -> None:
        try:
            self._run(str(self.bin / "pg_ctl"), "-D", str(self.dir / "data"), "-m", "immediate", "stop", check=False)
        finally:
            shutil.rmtree(self.dir, ignore_errors=True)


def available() -> bool:
    return psycopg is not None and _bin_dir() is not None


def fresh_database(cluster: Cluster, schema: bool = True):
    """A new empty database that looks like a new Supabase project, with supabase/schema.sql run in it (unless schema=False). Returns an open connection."""
    name = "wc_" + uuid.uuid4().hex[:10]
    with cluster.connect("postgres") as c:
        c.execute(f'create database "{name}"')
    conn = cluster.connect(name)
    conn.execute(STUB)
    if schema:
        conn.execute(SCHEMA.read_text(encoding="utf-8"))
    return conn


def add_user(conn, email: str) -> str:
    """Sign up a person (what Supabase does when someone creates an account): returns the user id."""
    return str(conn.execute("insert into auth.users (email) values (%s) returning id", (email,)).fetchone()[0])


@contextmanager
def acting_as(conn, uid: str | None, role: str = "authenticated"):
    """Run what follows the way Supabase would for a signed-in person (or for the public key alone, with uid None)."""
    conn.execute(f"set role {role}")
    conn.execute("select set_config('request.jwt.claim.sub', %s, false)", (uid or "",))
    try:
        yield conn
    finally:
        conn.execute("reset role")
        conn.execute("select set_config('request.jwt.claim.sub', '', false)")
