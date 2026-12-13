import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from codex_cli import CodexCloud
from direct import Direct, Profile
from main import create_app
from role_ipc import send_claude
from test_main import AUTH, KEY, wait_for
from test_phase2 import OWNER, OWNER_AUTH, THREAD


def test_codex_direct_start_and_continue_preserve_provider_output():
    class CLI:
        async def verify_account(self):
            pass

        async def run(self, args, *, prompt, on_event, timeout=None):
            assert timeout == 1500  # direct turns may run longer than the 120 s default
            calls.append(args)
            assert prompt == "hello"
            for event in (
                {"type": "thread.started", "thread_id": THREAD},
                {"type": "item.completed", "item": {"type": "agent_message", "text": "Hello"}},
                {"type": "turn.completed"},
            ):
                on_event(event)

    cloud = CodexCloud(CLI(), {})
    calls, references = [], []
    for session, model in ((None, "gpt-test"), (THREAD, None)):
        assert asyncio.run(cloud.direct("saved-env", session, model, "hello", references.append)) == {
            "session": THREAD, "text": "Hello",
        }
    assert calls[0][-5:] == ("--env", "saved-env", "--model", "gpt-test", "-")
    assert calls[1][-3:] == ("resume", THREAD, "-")
    assert all(reference.identifier == THREAD for reference in references)


def test_claude_uses_official_account_and_confirmed_existing_session():
    async def run(args, **kwargs):
        if args == ("auth", "status"):
            return b'{"authMethod":"claude.ai"}'
        assert args == ("-p", "--cloud", "session_example", "--output-format", "json")
        assert kwargs["prompt"] == "--not-an-option"
        return b'{"ok":true,"session_id":"session_example"}'

    value = asyncio.run(send_claude(SimpleNamespace(run=run), "session_example", "--not-an-option"))
    assert value == {"session": "session_example"}


def test_direct_requires_owner_scope_and_keeps_replay_single_send(tmp_path):
    class Agent:
        calls = 0

        async def send(self, environment, session, model, prompt, remember):
            self.calls += 1
            remember(THREAD)
            return {"session": THREAD, "text": "Codex reply"}

    agent = Agent()
    path = tmp_path / "db"
    direct = Direct(path, {"dev": Profile(name="Codex", provider="codex", environment="saved-env")},
                    {"codex": agent})
    with TestClient(create_app(path, KEY, owner_key=OWNER, direct=direct)) as client:
        request = {"id": str(uuid4()), "prompt": "Hello", "profile": "dev"}
        assert client.post("/direct/messages", json=request, headers=AUTH).status_code == 403
        denied = request | {"session": str(uuid4())}
        assert client.post("/direct/messages", json=denied, headers=OWNER_AUTH).status_code == 403
        url = f"/direct/messages/{request['id']}"
        for _ in range(2):
            assert client.post("/direct/messages", json=request, headers=OWNER_AUTH).status_code == 202
        wait_for(lambda: client.get(url, headers=OWNER_AUTH).json()["status"] == "completed")
        assert client.get(url, headers=OWNER_AUTH).json()["text"] == "Codex reply"
        assert agent.calls == 1
        assert client.get("/direct/profiles", headers=OWNER_AUTH).json()["profiles"][0]["sessions"] == [THREAD]
