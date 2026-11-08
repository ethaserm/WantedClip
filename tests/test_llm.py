import pytest

from freeopusclip.llm import LLMError, extract_json, make_llm


def test_plain_json():
    assert extract_json('{"clips": []}') == {"clips": []}


def test_code_fence_and_chatter():
    text = 'Sure! Here you go:\n```json\n{"clips": [{"start_id": 1}]}\n```\nHope that helps.'
    assert extract_json(text) == {"clips": [{"start_id": 1}]}


def test_think_block_removed():
    assert extract_json('<think>{"x": 1} hmm</think>{"clips": []}') == {"clips": []}


def test_garbage_raises():
    with pytest.raises(LLMError):
        extract_json("no json here")


def test_make_llm_none():
    assert make_llm("none") is None


def test_make_llm_needs_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(LLMError, match="GROQ_API_KEY"):
        make_llm("groq")


def test_make_llm_groq_with_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "x")
    assert make_llm("groq").model


def test_complete_json_retries_on_bad_reply():
    from freeopusclip.llm import _Base

    class Flaky(_Base):
        calls = 0

        def _chat(self, system, user):
            Flaky.calls += 1
            return "nope" if Flaky.calls == 1 else '{"ok": true}'

    assert Flaky().complete_json("s", "u") == {"ok": True}
    assert Flaky.calls == 2


def test_requests_do_not_use_pythons_default_user_agent():
    """Groq's firewall answers the default Python agent with HTTP 403 / error 1010, so the app must name itself."""
    import http.server
    import json
    import threading

    from freeopusclip.llm import USER_AGENT, _request
    seen = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen["ua"] = self.headers.get("User-Agent")
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            body = json.dumps({"ok": True}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    server = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert _request(f"http://127.0.0.1:{server.server_address[1]}/x", {"a": 1}, {"Authorization": "Bearer k"}, timeout=5) == {"ok": True}
    finally:
        server.shutdown()
    assert seen["ua"] == USER_AGENT and "Python-urllib" not in seen["ua"] and seen["ua"].startswith("Mozilla/5.0") and "FreeOpusClip/" in seen["ua"]
