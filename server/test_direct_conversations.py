"""Targeted checks for saved conversations, import, history, Claude session start and Stop."""
import asyncio
import json
import os
import stat
import sys
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import direct_conversations
from codex_cli import ACTIVE, CLIError, CodexCLI, interrupt_active
from direct import Direct, Profile, load_profiles
from dispatch_contract import NotSubmitted, SubmissionUncertain
from main import create_app
from test_main import KEY, wait_for
from test_phase2 import OWNER, OWNER_AUTH, THREAD

SESSION = "session_01HJKLMNOPQRSTUVWXYZ"
OTHER = "0198c1d2-3e4f-7a5b-8c6d-9e0f1a2b3c4e"


class Agent:
    def __init__(self, delay=0.0, session=THREAD, text="Codex reply"):
        self.calls, self.delay, self.session, self.text, self.stopped = [], delay, session, text, 0

    async def send(self, environment, session, model, prompt, remember):
        self.calls.append((session, model, prompt))
        remember(session or self.session)
        await asyncio.sleep(self.delay)
        if self.stopped:
            raise RuntimeError("interrupted")
        return {"session": session or self.session, "text": self.text}

    async def start(self, routine, prompt):
        self.calls.append(("start", routine, prompt))
        return {"session": SESSION}

    async def stop(self):
        self.stopped += 1


def client(tmp_path, profiles, agents, headers=OWNER_AUTH):
    path = tmp_path / "db"
    direct = Direct(path, profiles, agents)
    return TestClient(create_app(path, KEY, owner_key=OWNER, direct=direct), headers=headers), direct


def send(c, profile, prompt="Hello", **extra):
    body = {"id": str(uuid4()), "profile": profile, "prompt": prompt, **extra}
    assert c.post("/direct/messages", json=body).status_code == 202, body
    wait_for(lambda: c.get(f"/direct/messages/{body['id']}").json()["status"] != "sending")
    return c.get(f"/direct/messages/{body['id']}").json()


CODEX = {"dev": Profile(name="Codex dev", provider="codex", environment="saved-env", models=["m1"])}


def test_history_persists_and_conversations_are_listed_newest_first(tmp_path):
    codex = Agent()
    with client(tmp_path, CODEX, {"codex": codex})[0] as c:
        first = send(c, "dev", "Start the work")
        assert first["session"] == THREAD
        send(c, "dev", "Now add tests", session=THREAD)
        listing = c.get("/direct/conversations").json()
        assert [x["session"] for x in listing["conversations"]] == [THREAD]
        assert listing["conversations"][0]["preview"] == "Codex reply"
        assert listing["starters"] == [{"profile": "dev", "name": "Codex dev", "provider": "codex",
                                        "models": ["m1"], "can_start": True}]
        turns = c.get(f"/direct/conversations/dev/{THREAD}/turns").json()["turns"]
        assert [t["prompt"] for t in turns] == ["Start the work", "Now add tests"]
        assert all(t["status"] == "completed" and t["text"] == "Codex reply" for t in turns)


def test_history_survives_a_restart(tmp_path):
    with client(tmp_path, CODEX, {"codex": Agent()})[0] as c:
        send(c, "dev", "Remember me")
    with client(tmp_path, CODEX, {"codex": Agent()})[0] as c:
        turns = c.get(f"/direct/conversations/dev/{THREAD}/turns").json()["turns"]
        assert [t["prompt"] for t in turns] == ["Remember me"]


def test_import_rename_and_remove(tmp_path):
    with client(tmp_path, CODEX, {"codex": Agent()})[0] as c:
        assert c.post("/direct/messages", json={"id": str(uuid4()), "profile": "dev", "prompt": "x", "session": OTHER}).status_code == 403
        imported = c.post("/direct/conversations/import", json={"profile": "dev", "ref": OTHER.upper(), "title": "Auth‮ work"})
        assert imported.status_code == 200 and imported.json()["session"] == OTHER and imported.json()["title"] == "Auth work"
        assert send(c, "dev", "Continue", session=OTHER)["status"] == "completed"  # imports are authorized sessions
        renamed = c.post("/direct/conversations/rename", json={"profile": "dev", "session": OTHER, "title": "  Login\nfix  "})
        assert renamed.json()["title"] == "Login fix"
        assert c.post("/direct/conversations/rename", json={"profile": "dev", "session": THREAD, "title": "x"}).status_code == 404
        c.post("/direct/conversations/remove", json={"profile": "dev", "session": OTHER})
        assert OTHER not in [x["session"] for x in c.get("/direct/conversations").json()["conversations"]]
        assert c.post("/direct/messages", json={"id": str(uuid4()), "profile": "dev", "prompt": "x", "session": OTHER}).status_code == 403
        c.post("/direct/conversations/import", json={"profile": "dev", "ref": OTHER})  # re-import brings it back
        assert OTHER in [x["session"] for x in c.get("/direct/conversations").json()["conversations"]]


@pytest.mark.parametrize("ref", ["", "nope", "https://chatgpt.com/codex/" + OTHER, OTHER + "x", "--last"])
def test_invalid_codex_imports_are_rejected(tmp_path, ref):
    with client(tmp_path, CODEX, {"codex": Agent()})[0] as c:
        body = {"profile": "dev", "ref": ref or "x"}
        assert c.post("/direct/conversations/import", json=body).status_code == 422


def test_claude_import_accepts_links_and_rejects_lookalikes(tmp_path):
    profiles = {"cl": Profile(name="Claude", provider="claude", sessions=[SESSION], routine="general")}
    with client(tmp_path, profiles, {"claude": Agent()})[0] as c:
        ok = c.post("/direct/conversations/import", json={"profile": "cl", "ref": "https://claude.ai/code/session_ABCDEFGH12345678"})
        assert ok.status_code == 200 and ok.json()["url"] == "https://claude.ai/code/session_ABCDEFGH12345678"
        for bad in ("https://claude.ai.evil.example/code/session_ABCDEFGH12345678", "http://claude.ai/code/session_AB"):
            assert c.post("/direct/conversations/import", json={"profile": "cl", "ref": bad}).status_code == 422


def test_imports_and_titles_need_the_owner_key(tmp_path):
    with client(tmp_path, CODEX, {"codex": Agent()}, headers={})[0] as c:
        for path in ("/direct/conversations", f"/direct/conversations/dev/{THREAD}/turns"):
            assert c.get(path, headers={"Authorization": f"Bearer {KEY}"}).status_code in {401, 403}
        assert c.post("/direct/conversations/import", json={"profile": "dev", "ref": OTHER},
                      headers={"Authorization": f"Bearer {KEY}"}).status_code in {401, 403}


def test_claude_profile_can_start_a_new_session_through_its_routine(tmp_path):
    claude = Agent()
    profiles = {"cl": Profile(name="Claude", provider="claude", routine="general")}
    with client(tmp_path, profiles, {"claude": claude})[0] as c:
        result = send(c, "cl", "Add a health check")
        assert result["status"] == "queued" and result["session"] == SESSION
        assert claude.calls == [("start", "general", "Add a health check")]
        assert result["url"] == f"https://claude.ai/code/{SESSION}"
        again = send(c, "cl", "Also add docs", session=SESSION)  # follow-ups use the existing session path
        assert claude.calls[-1] == (SESSION, None, "Also add docs") and again["status"] == "queued"
        assert [x["session"] for x in c.get("/direct/conversations").json()["conversations"]] == [SESSION]


def test_claude_profile_without_sessions_or_routine_is_rejected(tmp_path):
    (tmp_path / "p.json").write_text(json.dumps({"cl": {"name": "C", "provider": "claude"}}))
    with pytest.raises(ValueError):
        load_profiles(tmp_path / "p.json")
    (tmp_path / "p.json").write_text(json.dumps({"cl": {"name": "C", "provider": "claude", "routine": "general"}}))
    assert load_profiles(tmp_path / "p.json")["cl"].routine == "general"
    (tmp_path / "p.json").write_text(json.dumps({"x": {"name": "C", "provider": "codex", "environment": "e", "routine": "r"}}))
    with pytest.raises(ValueError):
        load_profiles(tmp_path / "p.json")


def test_stop_interrupts_only_a_running_codex_turn_and_reports_stopped(tmp_path):
    codex = Agent(delay=0.6)
    with client(tmp_path, CODEX, {"codex": codex})[0] as c:
        body = {"id": str(uuid4()), "profile": "dev", "prompt": "long task"}
        c.post("/direct/messages", json=body)
        assert c.post(f"/direct/messages/{body['id']}/stop").json() == {"status": "stop requested"}
        codex.stopped = 1
        wait_for(lambda: c.get(f"/direct/messages/{body['id']}").json()["status"] != "sending")
        assert c.get(f"/direct/messages/{body['id']}").json()["status"] == "stopped"
        assert c.post(f"/direct/messages/{body['id']}/stop").json() == {"status": "stopped"}
        assert c.post(f"/direct/messages/{uuid4()}/stop").status_code == 404


def test_stop_is_refused_for_claude_because_nothing_runs(tmp_path):
    profiles = {"cl": Profile(name="Claude", provider="claude", routine="general")}
    with client(tmp_path, profiles, {"claude": Agent()})[0] as c:
        done = send(c, "cl", "Go")
        assert c.post(f"/direct/messages/{done['id']}/stop").status_code == 409


def test_a_failed_turn_without_stop_stays_unknown(tmp_path):
    class Broken(Agent):
        async def send(self, *a):
            raise RuntimeError("provider dropped the connection")

    with client(tmp_path, CODEX, {"codex": Broken()})[0] as c:
        assert send(c, "dev", "x")["status"] == "unknown"


# ---- role-side pieces ------------------------------------------------------------------------------


def fake_codex(tmp_path, body):
    path = tmp_path / "codex"
    path.write_text(f"#!{sys.executable}\nimport json, os, sys, time, signal\n{body}")
    path.chmod(0o700)
    return CodexCLI(path, tmp_path, tmp_path, enabled=True, timeout=5, simulation=True)


def test_only_an_explicit_per_call_timeout_may_exceed_the_default_cap(tmp_path):
    cli = fake_codex(tmp_path, "print('ok')\n")
    with pytest.raises(CLIError):
        asyncio.run(cli.run(("x",), timeout=1801))
    with pytest.raises(CLIError):
        asyncio.run(CodexCLI(cli.executable, tmp_path, tmp_path, enabled=True, timeout=121, simulation=True).run(("x",)))
    assert asyncio.run(cli.run(("x",), timeout=1500)) == b"ok\n"


def test_interrupt_reaches_the_running_cli_and_the_registry_is_cleaned(tmp_path):
    cli = fake_codex(tmp_path, "signal.signal(signal.SIGINT, lambda *a: (print('interrupted'), sys.exit(130)))\n"
                               "print('started', flush=True)\ntime.sleep(20)\n")

    async def scenario():
        task = asyncio.create_task(cli.run(("x",), timeout=60))
        for _ in range(100):
            if ACTIVE:
                break
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.3)
        assert interrupt_active() == 1
        with pytest.raises(CLIError):
            await task
        assert not ACTIVE and interrupt_active() == 0

    asyncio.run(scenario())


class _Reply:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, *a):
        return json.dumps(self.body).encode()


def routine(tmp_path, mode=0o600):
    token = tmp_path / "token"
    token.write_text("tok\n")
    token.chmod(mode)
    return {"fire_url": "https://api.anthropic.com/v1/claude_code/routines/trig_1/fire", "token_file": str(token)}


def test_fire_routine_sends_the_documented_request(tmp_path, monkeypatch):
    seen = {}

    def opened(request, timeout):
        seen.update(url=request.full_url, auth=request.get_header("Authorization"), body=json.loads(request.data),
                    beta=request.get_header("Anthropic-beta"))
        return _Reply({"type": "routine_fire", "claude_code_session_id": SESSION})

    monkeypatch.setattr(direct_conversations.urllib.request, "urlopen", opened)
    assert direct_conversations.fire_routine(routine(tmp_path), "do it", os.geteuid()) == {"session": SESSION}
    assert seen["auth"] == "Bearer tok" and seen["body"] == {"text": "do it"}
    assert seen["beta"] == "experimental-cc-routine-2026-04-01"


def test_fire_routine_is_strict_about_the_token_file_and_url(tmp_path, monkeypatch):
    monkeypatch.setattr(direct_conversations.urllib.request, "urlopen", lambda *a, **k: pytest.fail("must not call"))
    with pytest.raises(NotSubmitted):  # readable by others
        direct_conversations.fire_routine(routine(tmp_path, 0o644), "x", os.geteuid())
    with pytest.raises(NotSubmitted):  # owned by another identity
        direct_conversations.fire_routine(routine(tmp_path), "x", os.geteuid() + 1)
    bad = routine(tmp_path) | {"fire_url": "https://evil.example/v1/claude_code/routines/t/fire"}
    with pytest.raises(NotSubmitted):
        direct_conversations.fire_routine(bad, "x", os.geteuid())


def test_fire_routine_separates_refusal_from_uncertainty(tmp_path, monkeypatch):
    import urllib.error

    def refused(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 401, "no", {}, None)

    monkeypatch.setattr(direct_conversations.urllib.request, "urlopen", refused)
    with pytest.raises(NotSubmitted):
        direct_conversations.fire_routine(routine(tmp_path), "x", os.geteuid())

    def broken(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 502, "bad", {}, None)

    monkeypatch.setattr(direct_conversations.urllib.request, "urlopen", broken)
    with pytest.raises(SubmissionUncertain):
        direct_conversations.fire_routine(routine(tmp_path), "x", os.geteuid())

    def lost(request, timeout):
        raise TimeoutError

    monkeypatch.setattr(direct_conversations.urllib.request, "urlopen", lost)
    with pytest.raises(SubmissionUncertain):
        direct_conversations.fire_routine(routine(tmp_path), "x", os.geteuid())
    monkeypatch.setattr(direct_conversations.urllib.request, "urlopen", lambda r, timeout: _Reply({"claude_code_session_id": "bad"}))
    with pytest.raises(SubmissionUncertain):
        direct_conversations.fire_routine(routine(tmp_path), "x", os.geteuid())
