"""Secure connections on a school or work network: a certificate that Python 3.13's extra-strict check refuses ("Missing Authority Key Identifier")
must not stop the app, and the checks that matter (a trusted authority, the right site) must stay on. A real TLS server with real certificates."""
import json
import re
import shutil
import socket
import ssl
import subprocess
import threading

import pytest

from wantedclip import llm, net, streamclip, ytupload
from wantedclip.gui import radar

pytestmark = pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl not installed")


def run(*args, cwd):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


def make_ca(d, name):
    run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", f"{name}.key", "-out", f"{name}.pem", "-days", "2", "-subj", f"/CN={name}", cwd=d)


def make_leaf(d, name, ca, sans):
    """A certificate signed by `ca` that has no Authority Key Identifier, the way a network that looks inside secure connections makes them."""
    run("openssl", "req", "-newkey", "rsa:2048", "-nodes", "-keyout", f"{name}.key", "-out", f"{name}.csr", "-subj", "/CN=site", cwd=d)
    (d / f"{name}.ext").write_text(f"subjectAltName={sans}\nbasicConstraints=CA:FALSE\nauthorityKeyIdentifier=none\n")
    run("openssl", "x509", "-req", "-in", f"{name}.csr", "-CA", f"{ca}.pem", "-CAkey", f"{ca}.key", "-CAcreateserial", "-out", f"{name}.pem", "-days", "2", "-extfile", f"{name}.ext", cwd=d)


@pytest.fixture(scope="module")
def certs(tmp_path_factory):
    d = tmp_path_factory.mktemp("certs")
    make_ca(d, "school")
    make_ca(d, "stranger")
    make_leaf(d, "right", "school", "IP:127.0.0.1")
    make_leaf(d, "wrongname", "school", "DNS:other.example")
    assert "Authority Key Identifier" not in subprocess.run(["openssl", "x509", "-in", "right.pem", "-noout", "-text"], cwd=d, capture_output=True, text=True).stdout
    return d


def serve(d, leaf):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(d / f"{leaf}.pem", d / f"{leaf}.key")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(8)
    body = json.dumps({"ok": True, "data": []}).encode()

    def loop():
        while True:
            try:
                c, _ = sock.accept()
                s = ctx.wrap_socket(c, server_side=True)
                got = b""
                while b"\r\n\r\n" not in got:
                    got += s.recv(65536)
                head, _, rest = got.partition(b"\r\n\r\n")
                need = int((re.search(rb"content-length: *(\d+)", head, re.I) or [0, b"0"])[1])
                while len(rest) < need:
                    rest += s.recv(65536)
                s.sendall(b"HTTP/1.0 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
                s.close()
            except OSError:
                if sock.fileno() < 0:
                    return
    threading.Thread(target=loop, daemon=True).start()
    return sock, f"https://127.0.0.1:{sock.getsockname()[1]}/v1/chat"


@pytest.fixture
def site(certs, monkeypatch):
    sock, url = serve(certs, "right")
    monkeypatch.setenv("SSL_CERT_FILE", str(certs / "school.pem"))             # this computer trusts the school's authority, like Windows would
    ytupload._opener.cache_clear()
    yield url
    ytupload._opener.cache_clear()
    sock.close()


def test_python_alone_refuses_such_a_certificate(site, certs):
    """What the screenshot showed: with Python's own default context this certificate is refused for a reason that has nothing to do with trust."""
    strict = ssl.create_default_context()
    if not strict.verify_flags & getattr(ssl, "VERIFY_X509_STRICT", 0):
        pytest.skip("this Python does not have the extra-strict check")
    import urllib.error
    import urllib.request
    with pytest.raises(urllib.error.URLError) as e:
        urllib.request.urlopen(site, context=strict, timeout=5)
    assert "Missing Authority Key Identifier" in str(e.value)


def test_the_ai_the_twitch_check_the_uploads_and_the_playlists_connect_anyway(site):
    assert llm._request(site, {"a": 1}, None, 5)["ok"] is True                                              # the AI (Groq)
    assert radar._http_json("GET", site)["ok"] is True                                                      # Twitch
    status, headers, body = ytupload._call("GET", site)                                                     # YouTube
    assert status == 200 and json.loads(body)["ok"] is True
    assert json.loads(streamclip.fetch_playlist(site))["ok"] is True                                       # a stream's playlist
    import urllib.request
    radar.urlopen_ok = urllib.request.urlopen(urllib.request.Request(site, data=b"hi", method="POST"), timeout=5, context=net.relaxed_context())
    radar.urlopen_ok.close()                                                                                # the phone alerts (ntfy) use the same context


def test_it_is_still_checked_that_the_authority_is_trusted(certs, monkeypatch):
    sock, url = serve(certs, "right")
    monkeypatch.setenv("SSL_CERT_FILE", str(certs / "stranger.pem"))                                        # this computer does not trust the school's authority
    ytupload._opener.cache_clear()
    try:
        with pytest.raises(llm.LLMError) as e:
            llm._request(url, {"a": 1}, None, 5)
        assert "CERTIFICATE_VERIFY_FAILED" in str(e.value) and "Missing Authority" not in str(e.value)       # refused because it is not trusted
        with pytest.raises(radar.RadarError):
            radar._http_json("GET", url)
        with pytest.raises(OSError):
            ytupload._call("GET", url)
    finally:
        ytupload._opener.cache_clear()
        sock.close()


def test_it_is_still_checked_that_the_certificate_is_for_that_site(certs, monkeypatch):
    sock, url = serve(certs, "wrongname")                                                                    # signed by the trusted authority, but made for another site
    monkeypatch.setenv("SSL_CERT_FILE", str(certs / "school.pem"))
    try:
        with pytest.raises(llm.LLMError) as e:
            llm._request(url, {"a": 1}, None, 5)
        assert "CERTIFICATE_VERIFY_FAILED" in str(e.value) and ("mismatch" in str(e.value).lower() or "doesn't match" in str(e.value).lower())
    finally:
        sock.close()


def test_the_secure_context_keeps_everything_but_the_fine_print_check():
    ctx = net.relaxed_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True
    assert not ctx.verify_flags & getattr(ssl, "VERIFY_X509_STRICT", 0)
    assert ctx.minimum_version >= ssl.TLSVersion.TLSv1_2
    strict = getattr(ssl, "VERIFY_X509_STRICT", 0)
    assert ssl.create_default_context().verify_flags & strict == strict                                       # Python's own default is untouched
