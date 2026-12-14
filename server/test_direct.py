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

        async def run(self, args, *, prompt, on_event):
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
    for environment, session, model in (("saved-env", None, "gpt-test"), (None, None, "gpt-test"), ("saved-env", THREAD, None)):
        assert asyncio.run(cloud.direct(environment, session, model, "hello", references.append)) == {
            "session": THREAD, "text": "Hello",
        }
    assert calls[0][-5:] == ("--env", "saved-env", "--model", "gpt-test", "-")
    assert calls[1][-3:] == ("--model", "gpt-test", "-")
    assert calls[2][-3:] == ("resume", THREAD, "-")
    assert all("--env" not in args for args in calls[1:])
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


@pytest.mark.parametrize("environment", ["saved-env", None])
def test_direct_requires_owner_scope_and_keeps_replay_single_send(tmp_path, environment):
    expected_environment = environment
    class Agent:
        calls = 0

        async def send(self, environment, session, model, prompt, remember):
            assert environment == expected_environment
            self.calls += 1
            remember(THREAD)
            return {"session": THREAD, "text": "Codex reply"}

    agent = Agent()
    path = tmp_path / "db"
    direct = Direct(path, {"dev": Profile(name="Codex", provider="codex", environment=environment)},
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
        next_id = str(uuid4())
        continuation = request | {"id": next_id, "session": THREAD}
        assert client.post("/direct/messages", json=continuation, headers=OWNER_AUTH).status_code == 202
        wait_for(lambda: client.get(f"/direct/messages/{next_id}", headers=OWNER_AUTH).json()["status"] == "completed")
        assert agent.calls == 2


def test_owner_can_edit_profiles_import_links_and_keep_settings_after_restart(tmp_path):
    class Agent:
        async def check(self):
            from codex_cli import DirectProblem
            raise DirectProblem("sign_in")

        async def send(self, environment, session, model, prompt, remember):
            assert (environment, session, model) == ("environment_1", None, "gpt-test")
            assert prompt == "Write concise replies\n\nUser message:\nHello"
            return {"session": THREAD, "text": "Reply"}

    path = tmp_path / "relay.db"
    agent = Agent()
    def app():
        return create_app(path, KEY, owner_key=OWNER, direct=Direct(path, {}, {"codex": agent}))

    data = {
        "id": "personal", "name": "Personal Codex", "provider": "codex",
        "environment": "https://chatgpt.com/codex/settings/environments/environment_1",
        "models": ["gpt-test"], "default_model": "gpt-test", "instructions": "Write concise replies",
    }
    with TestClient(app()) as client:
        assert client.post("/direct/profiles", json=data, headers=AUTH).status_code == 403
        assert client.post("/direct/profiles", json=data, headers=OWNER_AUTH).status_code == 200
        response = client.post("/direct/profiles/personal/sessions", headers=OWNER_AUTH,
                               json={"reference": f"https://chatgpt.com/codex/tasks/{THREAD}?x=1"})
        assert response.json() == {"session": THREAD}
        assert client.post("/direct/profiles", json=data | {"name": "Renamed"}, headers=OWNER_AUTH).status_code == 200
    with TestClient(app()) as client:
        profile = client.get("/direct/profiles", headers=OWNER_AUTH).json()["profiles"][0]
        assert profile["name"] == "Renamed" and profile["sessions"] == [THREAD]
        assert profile["environment"] == "environment_1" and profile["default_model"] == "gpt-test"
        check = client.post("/direct/profiles/personal/check", headers=OWNER_AUTH)
        assert check.status_code == 503 and "codex login --device-auth" in check.json()["detail"]
        uid = str(uuid4())
        assert client.post("/direct/messages", headers=OWNER_AUTH, json={
            "id": uid, "profile": "personal", "prompt": "Hello",
        }).status_code == 202
        wait_for(lambda: client.get(f"/direct/messages/{uid}", headers=OWNER_AUTH).json()["status"] == "completed")
