import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from codex_cli import CodexCloud, DirectProblem
from direct import Direct, Profile, session_reference
from main import create_app
from role_ipc import discover_codex, send_claude
from test_main import AUTH, KEY, wait_for
from test_phase2 import OWNER, OWNER_AUTH, THREAD, fake_cli


def test_direct_discovery_separates_local_and_cloud_and_scopes_history(tmp_path):
    cli = fake_cli(tmp_path, f"""
assert sys.argv[1:3] == ['app-server', '--stdio']
initialized = False
for line in sys.stdin:
    req = json.loads(line)
    method, params = req['method'], req.get('params', {{}})
    if method == 'initialized':
        initialized = True
        continue
    if method == 'initialize':
        value = {{}}
    elif method == 'thread/list':
        assert initialized and params['currentAccountOnly']
        chosen = params.get('includedThreadIds', [{THREAD!r}])
        value = {{'data': [{{'id': {THREAD!r}, 'name': 'Local draft', 'model': 'gpt-test',
                           'gitInfo': {{'originUrl': 'git@github.com:example/demo.git'}}}}]
                           if {THREAD!r} in chosen else []}}
    elif method == 'thread/items/list':
        assert initialized and params['threadId'] == {THREAD!r}
        value = {{'data': [
            {{'item': {{'type': 'userMessage', 'id': 'u', 'content': [{{'type': 'text', 'text': 'Hi'}}]}}}},
            {{'item': {{'type': 'commandExecution', 'id': 'ignored', 'aggregatedOutput': 'private'}}}},
            {{'item': {{'type': 'agentMessage', 'id': 'a', 'text': 'Hello'}}}},
        ], 'nextCursor': 'later'}}
    elif method == 'model/list':
        assert initialized and not params['includeHidden']
        value = {{'data': [{{'model': 'gpt-test', 'displayName': 'Example model', 'isDefault': True}}]}}
    else:
        raise AssertionError(method)
    print(json.dumps({{'id': req['id'], 'result': value}}), flush=True)
""")

    class Agent:
        async def discover(self, operation, *, cursor, query="", thread=None):
            return await discover_codex(cli, {"operation": operation, "cursor": cursor, "query": query, "thread": thread})

    cloud_id = str(uuid4())
    path = tmp_path / "relay.db"
    direct = Direct(path, {"codex": Profile(name="Codex", provider="codex", sessions=[cloud_id])}, {"codex": Agent()})
    listing = "/direct/discovery/codex/conversations"
    local_history = "/direct/discovery/codex/local/{}/history"
    with TestClient(create_app(path, KEY, owner_key=OWNER, direct=direct)) as client:
        assert client.get(listing, headers=AUTH).status_code == 403
        cloud = client.get(listing, params={"q": cloud_id[:8]}, headers=OWNER_AUTH).json()
        assert cloud["scope"] == "cloud" and cloud["provider_listing"] is False
        assert [entry["id"] for entry in cloud["conversations"]] == [cloud_id]
        local = client.get(listing, params={"scope": "local"}, headers=OWNER_AUTH)
        assert local.headers["Cache-Control"] == "no-store"
        assert local.json()["scope"] == "local"
        assert local.json()["conversations"][0]["repository"] == "example/demo"
        assert client.get(local_history.format(cloud_id), headers=OWNER_AUTH).status_code == 404
        history = client.get(local_history.format(THREAD), headers=OWNER_AUTH).json()
        assert history == {"scope": "local", "messages": [
            {"id": "u", "role": "user", "text": "Hi"},
            {"id": "a", "role": "assistant", "text": "Hello"},
        ], "next_cursor": "later"}
        models = client.get("/direct/discovery/codex/models", headers=OWNER_AUTH).json()
        assert models["cloud_availability_verified"] is False
        assert models["models"][0]["id"] == "gpt-test"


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


def test_codex_direct_logs_sanitized_failure_without_redispatch(tmp_path, caplog):
    cli = fake_cli(
        tmp_path,
        "assert sys.stdin.read() == 'private-prompt'\n"
        "with open('sends', 'a') as calls: calls.write('sent\\n')\n"
        f"print(json.dumps({{'type': 'thread.started', 'thread_id': {THREAD!r}}}), flush=True)\n"
        "print(json.dumps({'type': 'turn.failed', 'error': {'message': 'connection refused: private-url'}}))\n"
        "sys.stderr.write('private-output ' * 16000)\n"
        "sys.stderr.write('dns error: private-prompt; token=private-key\\n')\n"
        "raise SystemExit(7)\n",
    )
    refs = []
    with pytest.raises(DirectProblem) as failure:
        asyncio.run(CodexCloud(cli, {}).direct(None, None, None, "private-prompt", refs.append))
    assert failure.value.uncertain
    assert (tmp_path / "sends").read_text() == "sent\n"
    assert [ref.identifier for ref in refs] == [THREAD]
    assert "exit=7" in caplog.text
    assert "stderr_hints=dns" in caplog.text
    assert "event_stage=turn-failed" in caplog.text
    assert "event_hints=connect" in caplog.text
    assert "thread_seen=True completed=False" in caplog.text
    assert "private-" not in caplog.text
    assert THREAD not in caplog.text


def test_claude_uses_official_account_and_confirmed_existing_session():
    async def run(args, **kwargs):
        if args == ("auth", "status", "--json"):
            return b'{"loggedIn":true,"authMethod":"claude.ai","apiProvider":"firstParty"}'
        assert args == ("-p", "--cloud", "session_example", "--output-format", "json")
        assert kwargs["prompt"] == "--not-an-option"
        return b'{"ok":true,"session_id":"session_example"}'

    value = asyncio.run(send_claude(SimpleNamespace(run=run), "session_example", "--not-an-option"))
    assert value == {"session": "session_example"}
    assert session_reference("claude", "claude.ai/code/session_example?from=cli") == "session_example"


@pytest.mark.parametrize("status, error, reason, uncertain", [
    ('{"loggedIn":false,"authMethod":"none","apiProvider":"firstParty"}', "", "sign_in", False),
    ('{"loggedIn":true,"authMethod":"apiKey","apiProvider":"firstParty"}', "", "sign_in", False),
    ('{"loggedIn":true,"authMethod":"claude.ai","apiProvider":"firstParty"}',
     "Cloud sessions are disabled by your organization's policy.", "policy", True),
])
def test_claude_reports_account_and_policy_errors(tmp_path, status, error, reason, uncertain):
    cli = fake_cli(tmp_path, (
        "if sys.argv[1:] == ['auth', 'status', '--json']:\n"
        f"    print({status!r})\n"
        "    raise SystemExit(0 if json.loads(" + repr(status) + ")['loggedIn'] else 1)\n"
        "Path('submitted').touch()\n"
        f"print({error!r}, file=sys.stderr)\n"
        "raise SystemExit(1)\n"
    ))
    with pytest.raises(DirectProblem) as failure:
        asyncio.run(send_claude(cli, "session_example", "Hello"))
    assert (failure.value.reason, failure.value.uncertain) == (reason, uncertain)
    assert (tmp_path / "submitted").exists() == uncertain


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


@pytest.mark.parametrize("provider", ["claude", "codex"])
def test_profile_with_provider_defaults_accepts_null_and_legacy_blanks(tmp_path, provider):
    path = tmp_path / "relay.db"
    direct = Direct(path, {}, {"codex": object(), "claude": object()})
    with TestClient(create_app(path, KEY, owner_key=OWNER, direct=direct)) as client:
        data = {"id": "personal", "name": "Personal", "provider": provider, "models": []}
        for unset in (None, ""):
            response = client.post("/direct/profiles", headers=OWNER_AUTH, json=data | {
                "environment": unset, "default_model": unset,
            })
            assert response.status_code == 200, response.text
            profile, = client.get("/direct/profiles", headers=OWNER_AUTH).json()["profiles"]
            assert profile["models"] == []
            assert profile["environment"] is None
            assert profile["default_model"] is None

        response = client.post("/direct/profiles", headers=OWNER_AUTH, json=data | {"default_model": "gpt-test"})
        assert response.status_code == 422
        expected = "existing session" if provider == "claude" else "choose a default"
        assert expected in response.json()["detail"]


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


def test_project_pilot_approval_restart_and_artifact(tmp_path):
    from project_pilot import ProjectPilot

    class Github:
        owner = "example"
        template = "example/starter"

        def create(self, project):
            return {"repo_id": 123, "base": "main"}

        def inspect(self, project):
            if project["state"] == "ready":
                return {"previous": "a" * 40, "workflow": "b" * 40}
            return {"sha": "c" * 40, "artifact": "https://github.com/example/demo/actions/runs/1/artifacts/2"}

    calls = []

    class Codex:
        async def send(self, environment, session, model, prompt, remember):
            calls.append((environment, session))
            remember(THREAD)
            return {"session": THREAD, "text": "Pushed"}

    path = tmp_path / "relay.db"
    pilot = ProjectPilot(path, Github(), Codex())
    uid = str(uuid4())
    url = "/projects/" + uid
    with TestClient(create_app(path, KEY, owner_key=OWNER, pilot=pilot)) as client:
        data = dict(idea="Create a calculator", target="Browser", acceptance="Add", name="demo",
                    tasks=["Add", "Test"], iterations=2, minutes=10)
        assert client.post(url, json=data, headers=OWNER_AUTH).json()["state"] == "draft"
        assert client.post(url + "/create", json={}, headers=AUTH).status_code == 403
        assert client.post(url + "/create", json={}, headers=OWNER_AUTH).status_code == 200
        assert client.post(url + "/create", json={}, headers=OWNER_AUTH).status_code == 409

        def advance():
            asyncio.run(pilot.advance(pilot.load(uid)))

        advance()
        assert client.post(url + "/start", json={"environment": "demo"}, headers=OWNER_AUTH).status_code == 200
        advance()
        client.post(url + "/pause", json={}, headers=OWNER_AUTH)
        advance()
        assert not calls
        client.post(url + "/resume", json={}, headers=OWNER_AUTH)
        advance()
        pilot.initialize()
        advance()
        advance()
        advance()
        result = client.get("/projects", headers=OWNER_AUTH).json()["projects"][0]
        assert result["state"] == "complete" and result["results"][1]["artifact"]
        assert calls == [("demo", None), ("demo", THREAD)]
        pilot.save(result | {"state": "sending"})
        pilot.initialize()
        advance()
        assert pilot.load(uid)["state"] == "unknown" and len(calls) == 2


def test_pilot_requires_matching_commit_and_build(monkeypatch):
    from project_pilot import PilotGitHub

    sha, previous = "c" * 40, "a" * 40
    data = {
        "repos/example/demo": {"full_name": "example/demo", "private": True, "id": 1, "default_branch": "main"},
        "repos/example/demo/git/ref/heads/work": {"object": {"sha": sha}},
        f"repos/example/demo/commits/{sha}": {"commit": {"message": "Unrelated"}},
        f"repos/example/demo/compare/{previous}...{sha}?per_page=100": {
            "status": "ahead", "merge_base_commit": {"sha": previous}},
        f"repos/example/demo/contents/.github/workflows/agentrelay.yml?ref={sha}": {"sha": "b" * 40},
        f"repos/example/demo/actions/workflows/agentrelay.yml/runs?head_sha={sha}&event=push&per_page=100": {
            "workflow_runs": [{"id": 44, "head_sha": sha, "head_branch": "work", "head_repository": {"id": 1},
                               "status": "completed", "event": "push", "conclusion": "success"}]},
        "repos/example/demo/actions/runs/44/artifacts?per_page=100": {
            "artifacts": [{"id": 7, "name": "agentrelay-build", "expired": False, "size_in_bytes": 123}]},
    }
    monkeypatch.setattr("project_pilot.GitHubReader.get", lambda self, path: data[path])
    github = PilotGitHub("example", "example/template", "test")
    project = dict(repo="example/demo", repo_id=1, base="main", state="waiting", branch="work",
                   previous=previous, workflow="b" * 40, results=[{"marker": "AgentRelay-Task: abc"}])
    assert github.inspect(project) is None
    data[f"repos/example/demo/commits/{sha}"]["commit"]["message"] = "Build\nAgentRelay-Task: abc"
    assert github.inspect(project)["artifact"] == "https://github.com/example/demo/actions/runs/44/artifacts/7"


def test_static_project_handoff_waits_for_resume_and_never_runs_html(tmp_path):
    from project_pilot import ProjectPilot

    published = []
    html = "<!doctype html><html><body>Calculator</body></html>"

    class Codex:
        async def send(self, environment, session, model, prompt, remember):
            assert "Do not push" in prompt
            remember(THREAD)
            return {"text": html}

    github = SimpleNamespace(owner="example", template="example/demo",
                             publish_site=lambda project, content: published.append(content))
    pilot = ProjectPilot(tmp_path / "relay.db", github, Codex())
    pilot.initialize()
    uid = str(uuid4())
    project = dict(id=uid, state="next", paused=False, site=True, tasks=["Add"],
                   results=[], repo="example/test", branch="work", previous="a" * 40,
                   template=github.template, idea="Calculator", target="Web", acceptance="Add",
                   thread=None, environment="sample")
    from dispatch import connect
    import json
    with connect(pilot.path) as db:
        db.execute("INSERT INTO pilot_projects VALUES (?,?)", (uid, json.dumps(project)))
    asyncio.run(pilot.advance(project))
    result = pilot.load(uid)
    assert result["state"] == "generated" and not published
    asyncio.run(pilot.advance(result | {"paused": True}))
    assert not published
    asyncio.run(pilot.advance(result))
    assert pilot.load(uid)["state"] == "waiting" and published == [html]
