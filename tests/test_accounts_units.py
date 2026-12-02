"""The small parts of accounts that need no database: the settings, the computer code, how the public key is sent, and what the page and the notes say."""
import hashlib
import re
from pathlib import Path

from wantedclip import account as acc, cloud

ROOT = Path(__file__).resolve().parent.parent


def test_accounts_are_off_until_both_values_are_set_and_look_right(monkeypatch):
    monkeypatch.setattr(cloud, "SUPABASE_URL", "")
    monkeypatch.setattr(cloud, "SUPABASE_ANON_KEY", "")
    monkeypatch.delenv("WANTEDCLIP_SUPABASE_URL", raising=False)
    monkeypatch.delenv("WANTEDCLIP_SUPABASE_KEY", raising=False)
    assert cloud.config() == ("", "")
    monkeypatch.setattr(cloud, "SUPABASE_URL", "https://abcdefgh.supabase.co/")
    assert cloud.config() == ("", "")                                                       # a key is needed too
    monkeypatch.setattr(cloud, "SUPABASE_ANON_KEY", " eyJkey ")
    assert cloud.config() == ("https://abcdefgh.supabase.co", "eyJkey")                     # tidied
    monkeypatch.setenv("WANTEDCLIP_SUPABASE_URL", "http://evil.example.com")
    assert cloud.config() == ("", "")                                                       # plain http to anywhere but this computer is refused
    monkeypatch.setenv("WANTEDCLIP_SUPABASE_URL", "http://127.0.0.1:5555")
    assert cloud.config()[0] == "http://127.0.0.1:5555"


def test_the_shipped_files_hold_no_secret_and_accounts_start_switched_off():
    text = (ROOT / "wantedclip" / "cloud.py").read_text(encoding="utf-8")
    assert "service_role" not in re.sub(r'""".*?"""', "", text, flags=re.S).replace("NEVER put the \"service_role\" key", "")        # the only mention is the warning
    values = dict(re.findall(r'^(SUPABASE_\w+) = "(.*)"$', text, flags=re.M))
    for v in values.values():
        assert v == "" or v.startswith(("https://", "eyJ", "sb_publishable_")), "only a public address or a public key may be here"


def test_the_computer_code_is_stable_one_way_and_not_the_machine_id(monkeypatch):
    a, b = acc.device_code(), acc.device_code()
    assert a == b and re.fullmatch(r"[0-9a-f]{32}", a)
    assert a != hashlib.sha256(b"").hexdigest()[:32]


def test_the_public_key_is_sent_as_a_login_only_when_it_is_one():
    seen = []

    def http(method, url, headers, body):
        seen.append(headers)
        return 200, b"{}"
    old = acc.Account("/tmp/x", url="https://x.supabase.co", key="eyJabc.def.ghi", http=http)
    new = acc.Account("/tmp/x", url="https://x.supabase.co", key="sb_publishable_abc", http=http)
    old._call("POST", "/auth/v1/signup", {})
    new._call("POST", "/auth/v1/signup", {})
    new._call("POST", "/rest/v1/rpc/wc_check_in", {}, token="user-token")
    assert seen[0]["Authorization"] == "Bearer eyJabc.def.ghi" and seen[0]["apikey"] == "eyJabc.def.ghi"
    assert "Authorization" not in seen[1] and seen[1]["apikey"] == "sb_publishable_abc"                 # the newer key is not a login
    assert seen[2]["Authorization"] == "Bearer user-token"


def test_the_page_has_the_account_screens_and_the_owner_menu_and_the_notes_say_how_to_set_it_up():
    html = (ROOT / "wantedclip" / "gui" / "static" / "index.html").read_text(encoding="utf-8")
    assert '/static/accounts.js' in html and 'id="nav-admin"' in html and 'id="nav-owner"' in html
    guide = (ROOT / "supabase" / "README.md").read_text(encoding="utf-8")
    assert "schema.sql" in guide and "is_admin = true" in guide and "NEVER copy the `service_role`" in guide
    sql = (ROOT / "supabase" / "schema.sql").read_text(encoding="utf-8")
    assert "enable row level security" in sql and sql.count("revoke all on") >= 8 and "service_role" not in sql
