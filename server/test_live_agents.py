"""Smoke and regression tests for the live gateway, using fake codex and claude executables.

These prove the gateway's own behaviour: argv, stdin, environment, event mapping, failure reporting and
state. They cannot prove what the real providers do; that is checked by the owner's first real message.
"""

import json
import os
import stat
import sys
import time
import urllib.error
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import live_agents

KEY = "b" * 64
AUTH = {"Authorization": f"Bearer {KEY}"}
THREAD = "0198c1d2-3e4f-7a5b-8c6d-9e0f1a2b3c4d"
SESSION = "session_01HJKLMNOPQRSTUVWXYZ"


def script(path, body):
    path.write_text(f"#!{sys.executable}\nimport json, os, sys, time\n{body}")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


CODEX_OK = f"""
args = sys.argv[1:]
if args[-2:] == ['login', 'status']:
    print('Logged in using ChatGPT', file=sys.stderr); sys.exit(0)
assert set(os.environ) <= {{'PATH', 'LANG', 'HOME', 'CODEX_HOME'}}, sorted(os.environ)
with open(os.environ['HOME'] + '/calls', 'a') as f:
    f.write(json.dumps([args, sys.stdin.read()]) + '\\n')
print(json.dumps({{'type': 'thread.started', 'thread_id': {THREAD!r}}}), flush=True)
print(json.dumps({{'type': 'item.started', 'item': {{'id': '1', 'type': 'command_execution', 'command': 'ls'}}}}), flush=True)
print(json.dumps({{'type': 'item.completed', 'item': {{'id': '2', 'type': 'agent_message', 'text': 'Done: edited README'}}}}), flush=True)
print(json.dumps({{'type': 'turn.completed', 'usage': {{}}}}), flush=True)
"""

CODEX_FAIL = """
args = sys.argv[1:]
if args[-2:] == ['login', 'status']:
    print('Logged in using ChatGPT', file=sys.stderr); sys.exit(0)
print(json.dumps({'type': 'turn.failed', 'error': {'message': 'Environment not found'}}), flush=True)
sys.exit(1)
"""

CODEX_TRUNCATED = """
args = sys.argv[1:]
if args[-2:] == ['login', 'status']:
    print('Logged in using ChatGPT', file=sys.stderr); sys.exit(0)
print(json.dumps({'type': 'item.completed', 'item': {'id': '2', 'type': 'agent_message', 'text': 'partial'}}), flush=True)
print('connection dropped', file=sys.stderr)
sys.exit(2)
"""

CODEX_SLOW = """
args = sys.argv[1:]
if args[-2:] == ['login', 'status']:
    print('Logged in using ChatGPT', file=sys.stderr); sys.exit(0)
import signal
signal.signal(signal.SIGINT, lambda *a: sys.exit(130))
print(json.dumps({'type': 'turn.started'}), flush=True)
time.sleep(30)
"""

CODEX_LOGGED_OUT = """
print('Not logged in', file=sys.stderr); sys.exit(1)
"""

CLAUDE_OK = f"""
args = sys.argv[1:]
if args[:2] == ['auth', 'status']:
    print(json.dumps({{'loggedIn': True}})); sys.exit(0)
assert set(os.environ) <= {{'PATH', 'LANG', 'HOME', 'CLAUDE_CONFIG_DIR'}}, sorted(os.environ)
text = sys.stdin.read()
with open(os.environ['HOME'] + '/claude-calls', 'a') as f:
    f.write(json.dumps([args, text]) + '\\n')
print(json.dumps({{'ok': True, 'session_id': args[args.index('--cloud') + 1], 'url': 'https://claude.ai/code/{SESSION}'}}))
"""

CLAUDE_ARCHIVED = f"""
args = sys.argv[1:]
if args[:2] == ['auth', 'status']:
    print(json.dumps({{'loggedIn': True}})); sys.exit(0)
print(json.dumps({{'ok': False, 'session_id': '{SESSION}', 'error': 'cloud session {SESSION} is archived and cannot accept new messages'}}))
sys.exit(1)
"""


def make(tmp_path, codex=CODEX_OK, claude=CLAUDE_OK):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    config = {
        "relay_key": KEY, "db": str(tmp_path / "live.db"), "home": str(home),
        "codex": {"binary": script(tmp_path / "codex", codex), "environments": {"demo": "env_demo123"}},
        "claude": {"binary": script(tmp_path / "claude", claude),
                   "routines": {"general": {"fire_url": "https://api.anthropic.com/v1/claude_code/routines/trig_1/fire",
                                            "token_file": str(tmp_path / "token")}}},
    }
    (tmp_path / "token").write_text("sk-ant-oat01-test\n")
    return live_agents.create_app(config), home


def wait_idle(client, chat_id):
    for _ in range(150):
        view = client.get(f"/live/chats/{chat_id}").json()
        if not view["running"]:
            return view
        time.sleep(0.05)
    raise AssertionError("run did not finish")


def new_chat(client, **body):
    response = client.post("/live/chats", json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def send(client, chat_id, text="Fix the bug", message_id=None):
    return client.post(f"/live/chats/{chat_id}/messages", json={"id": message_id or str(uuid4()), "text": text})


def kinds(view):
    return [e["kind"] for e in view["events"] if e["kind"] != "end"]


def test_requires_the_relay_key(tmp_path):
    app, _ = make(tmp_path)
    with TestClient(app) as client:
        assert client.get("/live/chats").status_code == 401
        assert client.get("/live/chats", headers={"Authorization": "Bearer " + "c" * 64}).status_code == 401
        assert client.get("/live/chats", headers=AUTH).status_code == 200


def test_status_reports_real_login_state(tmp_path):
    app, _ = make(tmp_path)
    with TestClient(app, headers=AUTH) as client:
        status = client.get("/live/status").json()
        assert status["codex"]["logged_in"] and status["codex"]["environments"] == ["demo"]
        assert status["codex"]["effort_supported"] is False
        assert status["claude"]["logged_in"] and status["claude"]["routines"] == ["general"]
    app, _ = make(tmp_path / "x" if (tmp_path / "x").mkdir() is None else tmp_path, codex=CODEX_LOGGED_OUT)
    with TestClient(app, headers=AUTH) as client:
        assert client.get("/live/status").json()["codex"]["logged_in"] is False


def test_codex_new_conversation_streams_real_events_and_saves_the_thread(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-leak")
    monkeypatch.setenv("RELAY_KEY", "must-not-leak")
    app, home = make(tmp_path)
    with TestClient(app, headers=AUTH) as client:
        chat = new_chat(client, provider="codex", environment="demo", model="some-model", title="Task")
        assert send(client, chat).status_code == 202
        view = wait_idle(client, chat)
        assert view["ref"] == THREAD
        assert kinds(view) == ["user", "status", "thread", "status", "agent", "done"]
        assert [e["text"] for e in view["events"] if e["kind"] == "agent"] == ["Done: edited README"]
        args, stdin = json.loads((home / "calls").read_text().splitlines()[0])
        assert args == ["exec", "-c", 'cli_auth_credentials_store="file"', "--cloud", "--env", "env_demo123",
                        "-m", "some-model", "--skip-git-repo-check", "--json", "-"]
        assert stdin == "Fix the bug"
        streamed = [json.loads(l) for l in client.get(f"/live/chats/{chat}/events").text.splitlines()]
        assert streamed[-1]["kind"] == "end" and streamed[0]["kind"] == "user"


def test_a_null_environment_means_the_account_default_and_sends_no_env_flag(tmp_path):
    app, home = make(tmp_path)
    app.state.gateway.config["codex"]["environments"] = {"default": None}
    with TestClient(app, headers=AUTH) as client:
        chat = new_chat(client, provider="codex", environment="default")
        send(client, chat)
        wait_idle(client, chat)
        args, _ = json.loads((home / "calls").read_text().splitlines()[0])
        assert "--env" not in args and args[-3:] == ["--skip-git-repo-check", "--json", "-"]


def test_codex_follow_up_resumes_the_same_thread_without_env_or_model(tmp_path):
    app, home = make(tmp_path)
    with TestClient(app, headers=AUTH) as client:
        chat = new_chat(client, provider="codex", ref=THREAD.upper())
        assert client.get(f"/live/chats/{chat}").json()["ref"] == THREAD
        send(client, chat, "Now add tests")
        wait_idle(client, chat)
        args, stdin = json.loads((home / "calls").read_text().splitlines()[0])
        assert args == ["exec", "-c", 'cli_auth_credentials_store="file"', "--cloud", "--skip-git-repo-check",
                        "--json", "resume", THREAD, "-"]
        assert "--env" not in args and "-m" not in args and stdin == "Now add tests"


def test_message_ids_make_retries_safe(tmp_path):
    app, home = make(tmp_path)
    with TestClient(app, headers=AUTH) as client:
        chat = new_chat(client, provider="codex", environment="demo")
        message_id = str(uuid4())
        assert send(client, chat, message_id=message_id).json() == {"status": "started"}
        wait_idle(client, chat)
        assert send(client, chat, message_id=message_id).json() == {"status": "duplicate"}
        assert len((home / "calls").read_text().splitlines()) == 1


def test_a_failing_run_reports_the_real_error_and_never_claims_success(tmp_path):
    app, _ = make(tmp_path, codex=CODEX_FAIL)
    with TestClient(app, headers=AUTH) as client:
        chat = new_chat(client, provider="codex", environment="demo")
        send(client, chat)
        view = wait_idle(client, chat)
        assert "done" not in kinds(view)
        assert [e["text"] for e in view["events"] if e["kind"] == "error"] == ["Environment not found"]


def test_a_run_that_stops_early_is_an_error_not_a_success(tmp_path):
    app, _ = make(tmp_path, codex=CODEX_TRUNCATED)
    with TestClient(app, headers=AUTH) as client:
        chat = new_chat(client, provider="codex", environment="demo")
        send(client, chat)
        view = wait_idle(client, chat)
        errors = [e["text"] for e in view["events"] if e["kind"] == "error"]
        assert "done" not in kinds(view) and "ended without completing" in errors[0] and "connection dropped" in errors[0]


def test_not_signed_in_blocks_sending_with_the_fix(tmp_path):
    app, home = make(tmp_path, codex=CODEX_LOGGED_OUT)
    with TestClient(app, headers=AUTH) as client:
        chat = new_chat(client, provider="codex", environment="demo")
        response = send(client, chat)
        assert response.status_code == 409 and "official login" in response.json()["detail"]
        assert not (home / "calls").exists()


def test_stop_interrupts_the_running_codex_task(tmp_path):
    app, _ = make(tmp_path, codex=CODEX_SLOW)
    with TestClient(app, headers=AUTH) as client:
        chat = new_chat(client, provider="codex", environment="demo")
        send(client, chat)
        for _ in range(100):
            if client.get(f"/live/chats/{chat}").json()["running"] and live_agents_process(app, chat):
                break
            time.sleep(0.05)
        time.sleep(0.3)
        assert client.post(f"/live/chats/{chat}/stop").json()["status"] == "interrupt sent"
        view = wait_idle(client, chat)
        assert "done" not in kinds(view) and "error" in kinds(view)


def live_agents_process(app, chat):
    return app.state.gateway.runs.get(chat) is not None


def test_one_message_at_a_time_per_conversation(tmp_path):
    app, _ = make(tmp_path, codex=CODEX_SLOW)
    with TestClient(app, headers=AUTH) as client:
        chat = new_chat(client, provider="codex", environment="demo")
        send(client, chat)
        assert send(client, chat).status_code == 409
        client.post(f"/live/chats/{chat}/stop")
        wait_idle(client, chat)


@pytest.mark.parametrize("ref", ["", "not-a-uuid", "https://chatgpt.com/codex/tasks/" + THREAD, "--last", THREAD + " x"])
def test_bad_codex_imports_are_rejected(tmp_path, ref):
    app, _ = make(tmp_path)
    with TestClient(app, headers=AUTH) as client:
        body = {"provider": "codex", "ref": ref} if ref else {"provider": "codex"}
        assert client.post("/live/chats", json=body).status_code == 422


@pytest.mark.parametrize("ref,ok", [
    (SESSION, True), (f"https://claude.ai/code/{SESSION}", True), (f"claude.ai/code/{SESSION}?from=cli", True),
    (f"https://claude.ai.evil.example/code/{SESSION}", False), (f"http://claude.ai/code/{SESSION}", False),
    ("session_", False), ("https://claude.ai/chat/" + SESSION, False),
])
def test_claude_imports(tmp_path, ref, ok):
    app, _ = make(tmp_path)
    with TestClient(app, headers=AUTH) as client:
        response = client.post("/live/chats", json={"provider": "claude", "ref": ref})
        assert (response.status_code == 201) is ok
        if ok:
            assert response.json()["ref"] == SESSION and response.json()["url"] == f"https://claude.ai/code/{SESSION}"


def test_new_conversations_need_a_configured_environment_or_routine(tmp_path):
    app, _ = make(tmp_path)
    with TestClient(app, headers=AUTH) as client:
        assert client.post("/live/chats", json={"provider": "codex", "environment": "nope"}).status_code == 422
        assert client.post("/live/chats", json={"provider": "claude", "routine": "nope"}).status_code == 422
        assert client.post("/live/chats", json={"provider": "claude", "routine": "general", "model": "x"}).status_code == 422


def test_claude_follow_up_uses_the_official_cli_and_returns_a_link_not_a_transcript(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-leak")
    app, home = make(tmp_path)
    with TestClient(app, headers=AUTH) as client:
        chat = new_chat(client, provider="claude", ref=SESSION)
        send(client, chat, "Please also update the docs")
        view = wait_idle(client, chat)
        args, stdin = json.loads((home / "claude-calls").read_text().splitlines()[0])
        assert args == ["-p", "--cloud", SESSION, "--output-format", "json"] and stdin == "Please also update the docs"
        assert kinds(view) == ["user", "status", "link", "done"]
        assert not [e for e in view["events"] if e["kind"] == "agent"]  # no invented replies
        assert "cannot read" in client.get("/live/status").json()["claude"]["reply_note"]


def test_archived_claude_session_is_marked_and_blocks_further_sends(tmp_path):
    app, _ = make(tmp_path, claude=CLAUDE_ARCHIVED)
    with TestClient(app, headers=AUTH) as client:
        chat = new_chat(client, provider="claude", ref=SESSION)
        send(client, chat)
        view = wait_idle(client, chat)
        assert view["state"] == "archived" and "archived" in [e["text"] for e in view["events"] if e["kind"] == "error"][0]
        assert send(client, chat).status_code == 409


def test_new_claude_session_starts_through_the_routine_and_saves_the_session(tmp_path, monkeypatch):
    seen = {}

    def fake_fire(routine, text):
        seen.update(routine=routine, text=text)
        return {"session": SESSION, "url": f"https://claude.ai/code/{SESSION}"}

    monkeypatch.setattr(live_agents, "fire", fake_fire)
    app, _ = make(tmp_path)
    with TestClient(app, headers=AUTH) as client:
        chat = new_chat(client, provider="claude", routine="general")
        send(client, chat, "Add a health check endpoint")
        view = wait_idle(client, chat)
        assert view["ref"] == SESSION and seen["text"] == "Add a health check endpoint"
        assert kinds(view) == ["user", "status", "thread", "link", "done"]


class _Response:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, *a):
        return json.dumps(self.body).encode()


def routine(tmp_path):
    (tmp_path / "t").write_text("tok\n")
    return {"fire_url": "https://api.anthropic.com/v1/claude_code/routines/trig_1/fire", "token_file": str(tmp_path / "t")}


def test_fire_sends_the_documented_request_and_parses_the_session(tmp_path, monkeypatch):
    captured = {}

    def fake_open(request, timeout):
        captured.update(url=request.full_url, headers=dict(request.header_items()), body=json.loads(request.data))
        return _Response({"type": "routine_fire", "claude_code_session_id": SESSION,
                          "claude_code_session_url": f"https://claude.ai/code/{SESSION}"})

    monkeypatch.setattr(live_agents.urllib.request, "urlopen", fake_open)
    data = live_agents.fire(routine(tmp_path), "do it")
    assert data["session"] == SESSION and captured["body"] == {"text": "do it"}
    assert captured["headers"]["Anthropic-beta"] == "experimental-cc-routine-2026-04-01"
    assert captured["headers"]["Authorization"] == "Bearer tok"


def test_fire_failures_are_honest_about_whether_anything_started(tmp_path, monkeypatch):
    def refused(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 401, "no", {}, None)

    monkeypatch.setattr(live_agents.urllib.request, "urlopen", refused)
    with pytest.raises(live_agents.Reject, match="Nothing was started"):
        live_agents.fire(routine(tmp_path), "x")

    def lost(request, timeout):
        raise TimeoutError

    monkeypatch.setattr(live_agents.urllib.request, "urlopen", lost)
    with pytest.raises(live_agents.Reject, match="may or may not have started"):
        live_agents.fire(routine(tmp_path), "x")
    bad = routine(tmp_path) | {"fire_url": "https://evil.example/fire"}
    with pytest.raises(live_agents.Reject):
        live_agents.fire(bad, "x")


def test_rename_and_delete(tmp_path):
    app, _ = make(tmp_path)
    with TestClient(app, headers=AUTH) as client:
        chat = new_chat(client, provider="claude", ref=SESSION)
        assert client.patch(f"/live/chats/{chat}", json={"title": "Auth‮ review"}).json()["title"] == "Auth review"
        assert client.delete(f"/live/chats/{chat}").status_code == 204
        assert client.get(f"/live/chats/{chat}").status_code == 404
