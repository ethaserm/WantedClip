"""Where the accounts live: the owner's Supabase project (see supabase/README.md).

Both values below are PUBLIC on purpose: the address of the project and its "anon public" key. They only let the app talk to the database; what a person can
see or change is decided by the rules in supabase/schema.sql, which the key cannot get around. NEVER put the "service_role" key (or any secret) here.
While they are empty the app works without accounts, as it always did."""
from __future__ import annotations

import os

SUPABASE_URL = "https://xcomlosjtstejvfsbdrn.supabase.co"
SUPABASE_ANON_KEY = "sb_publishable_0GghbVdviFvUvZ21JFI3LA_aGJiyvtt"


def config() -> tuple[str, str]:
    """(project address, public key), or ("", "") when accounts are not set up. WANTEDCLIP_SUPABASE_URL / WANTEDCLIP_SUPABASE_KEY override them (for tests)."""
    url = (os.environ.get("WANTEDCLIP_SUPABASE_URL") or SUPABASE_URL).strip().rstrip("/")
    key = (os.environ.get("WANTEDCLIP_SUPABASE_KEY") or SUPABASE_ANON_KEY).strip()
    return (url, key) if key and (url.startswith("https://") or url.startswith("http://127.0.0.1")) else ("", "")
