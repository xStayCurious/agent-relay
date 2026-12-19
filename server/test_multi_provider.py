import json

import pytest
from fastapi.testclient import TestClient

from autopilot import Autopilot, agent_graph, clean_title
from claude_local import arguments, parse
from codex_cli import DirectProblem
from main import create_app
from test_autopilot import PLAN, FakeCodex, FakeGitHub
from test_main import KEY, wait_for
from test_phase2 import OWNER, OWNER_AUTH

SESSION = "0f8fad5b-d9cb-469f-a165-70867728950e"


class ReviewingCodex(FakeCodex):
    async def project_send(self, environment, session, model, prompt, remember):
        if "You review a pull request" in prompt:
            self.prompts.append((environment, session, prompt))
            return {"text": '{"approve": true, "notes": "Looks right"}', "session": "33333333-3333-4333-8333-333333333333"}
        reply = await super().project_send(environment, session, model, prompt, remember)
        if "Propose the development plan" in prompt or "Decide what comes next" in prompt:
            reply.setdefault("session", "44444444-4444-4444-8444-444444444444")
        return reply


class FakeClaude:
    """Stands in for the Claude role: per-turn usage, a reported model and observed rate limits."""

    def __init__(self, quota=False):
        self.calls, self.quota = [], quota

    async def project_send(self, environment, session, model, prompt, remember, effort=None):
        assert environment is None
        self.calls.append({"session": session, "model": model, "effort": effort, "prompt": prompt})
        if self.quota:
            raise DirectProblem("quota")
        if "Propose the development plan" in prompt:
            text = json.dumps(PLAN)
        elif "Decide what comes next" in prompt:
            text = '{"add_tasks": [], "done": false}'
        elif "CI build failed" in prompt:
            text = json.dumps({"summary": "Fixed", "edits": [{"path": "app/Main.kt", "old": "X", "new": "Y"}]})
        elif "developer agent" in prompt:
            name = "Split" if "Split bill" in prompt else "Main"
            text = json.dumps({"summary": f"Added {name}", "files": [{"path": f"app/{name}.kt", "content": "class X"}]})
        else:
            raise AssertionError(prompt)
        return {"session": session or f"{len(self.calls):08x}-d9cb-469f-a165-70867728950e", "text": text,
                "usage": {"input_tokens": 100, "cached_input_tokens": 50, "cache_write_input_tokens": 0,
                          "output_tokens": 20, "reasoning_output_tokens": None},
                "usage_kind": "per_turn", "confirmed_model": "claude-sonnet-test", "models": ["claude-sonnet-test"],
                "rate_limits": [{"window": "five_hour", "status": "allowed", "used_percent": 30, "resets_at": 99}]}


def start(client, config):
    pid = client.post("/projects", headers=OWNER_AUTH, json={
        "idea": "Tip", "name": "Tips", "planning": "immediate", "autonomy": "autonomous", "max_iterations": 10,
        "config": config}).json()["id"]

    def project():
        return client.get(f"/projects/{pid}", headers=OWNER_AUTH).json()

    wait_for(lambda: project()["status"] == "awaiting_approval")
    client.post(f"/projects/{pid}/approvals/{project()['approvals'][0]['id']}", headers=OWNER_AUTH, json={"decision": "approve"})
    return pid, project


def test_claude_develops_and_codex_reviews(tmp_path):
    path = str(tmp_path / "relay.db")
    codex, claude, github = ReviewingCodex(), FakeClaude(), FakeGitHub()
    pilot = Autopilot(path, codex, github, claude=claude, poll=0.01, backoff=0)
    with TestClient(create_app(path, KEY, owner_key=OWNER, autopilot=pilot)) as client:
        teams = client.get("/projects/teams", headers=OWNER_AUTH).json()
        assert {t["id"] for t in teams["teams"]} >= {"codex", "claude-codex-review"} and teams["default"] == "codex"
        pid, project = start(client, {"team": "claude-codex-review", "review": True,
                                      "agents": {"worker": {"model": "sonnet", "effort": "high"}}})
        wait_for(lambda: project()["status"] == "done")
        assert project()["name"] == "Tips"
        # Claude wrote both tasks and fixed the failed build in its own session; Codex planned and reviewed.
        assert len(claude.calls) == 3 and claude.calls[0]["effort"] == "high"
        fix = next(c for c in claude.calls if "CI build failed" in c["prompt"])
        # The troubleshooter seat has its own (default) model, so it gets a new session with transferred context
        # rather than resuming the worker's Sonnet session.
        assert fix["session"] is None and fix["model"] is None and "Earlier attempt on this task" in fix["prompt"]
        assert all(c["model"] == "sonnet" for c in claude.calls if c is not fix)
        assert sum("You review a pull request" in p for _, _, p in codex.prompts) == 2
        assert all("Claude Code session" in pr["body"] for pr in github.prs.values())

        activity = client.get(f"/projects/{pid}/activity", headers=OWNER_AUTH).json()
        workers = [t for t in activity["turns"] if t["provider"] == "claude"]
        assert all(t["confirmed_by"] == "reported" for t in workers)
        assert all(t["effort_applied"] == (t["role"] == "worker") for t in workers)
        assert activity["usage"]["by_provider"]["claude"]["input_tokens"] == 300
        assert activity["usage"]["coverage"] == "partial"  # FakeCodex reports no tokens
        effective = activity["effective"]["agents"]
        assert effective["worker"]["provider"] == "claude" and effective["reviewer"]["provider"] == "codex"
        assert effective["manager"]["effort_applied"] is False

        graph = client.get(f"/projects/{pid}/agents", headers=OWNER_AUTH).json()
        providers = {a["role"]: a["provider"] for a in graph["agents"]}
        assert providers["worker"] == "claude" and providers["manager"] == "codex" and providers["reviewer"] == "codex"
        assert all(a["state"] == "historical" for a in graph["agents"])  # the project is done
        assert any(e["kind"] == "delegated" for e in graph["edges"]) and graph["assignments"]
        claude_quota = next(p for p in client.get("/projects/providers", headers=OWNER_AUTH).json()["providers"]
                            if p["id"] == "claude")["quota"]
        assert claude_quota["available"] and claude_quota["windows"][0]["used_percent"] == 30

        assert client.post(f"/projects/{pid}/rename", headers=OWNER_AUTH, json={"name": "Tip jar"}).status_code == 202
        wait_for(lambda: project()["name"] == "Tip jar")


def test_exhausted_claude_fails_over_to_codex_with_owner_approval(tmp_path):
    path = str(tmp_path / "relay.db")
    codex, claude, github = FakeCodex(), FakeClaude(quota=True), FakeGitHub()
    pilot = Autopilot(path, codex, github, claude=claude, poll=0.01, backoff=0)
    with TestClient(create_app(path, KEY, owner_key=OWNER, autopilot=pilot)) as client:
        pid, project = start(client, {"agents": {"worker": {"provider": "claude", "fallback": {"provider": "codex"}},
                                                 "troubleshooter": {"provider": "claude", "fallback": {"provider": "codex"}}}})
        wait_for(lambda: any(a["kind"] == "failover" and a["status"] == "pending" for a in project()["approvals"]))
        assert len(claude.calls) == 1  # one definite refusal, no repeated dispatch
        health = {p["id"]: p["health"]["state"] for p in client.get("/projects/providers", headers=OWNER_AUTH).json()["providers"]}
        assert health == {"codex": "ok", "claude": "exhausted"}
        approval = next(a for a in project()["approvals"] if a["kind"] == "failover")
        client.post(f"/projects/{pid}/approvals/{approval['id']}", headers=OWNER_AUTH, json={"decision": "approve"})
        # The worker seat moved; the troubleshooter seat asks again rather than looping silently.
        wait_for(lambda: project()["status"] in {"done", "awaiting_approval"})
        if project()["status"] == "awaiting_approval":
            second = next(a for a in project()["approvals"] if a["kind"] == "failover" and a["status"] == "pending")
            client.post(f"/projects/{pid}/approvals/{second['id']}", headers=OWNER_AUTH, json={"decision": "approve"})
            wait_for(lambda: project()["status"] == "done")
        assert len(claude.calls) == 1 and any("developer agent" in p for _, _, p in codex.prompts)
        assert any(e["kind"] == "failover" for e in project()["events"])
        assert project()["effective"]["overrides"]["worker"]["provider"] == "codex"


def test_claude_stream_parsing_refuses_tools_and_api_keys():
    init = {"type": "system", "subtype": "init", "session_id": SESSION, "model": "claude-sonnet-x", "tools": [],
            "mcp_servers": [], "apiKeySource": "none", "claude_code_version": "2.1.347"}
    result = {"type": "result", "subtype": "success", "is_error": False, "result": '{"approve": true}', "session_id": SESSION,
              "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 7, "cache_creation_input_tokens": 1},
              "modelUsage": {"claude-sonnet-x": {"outputTokens": 5}, "claude-haiku-y": {"outputTokens": 1}}, "num_turns": 1}
    limit = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed_warning", "rateLimitType": "five_hour",
                                                            "utilization": 0.82, "resetsAt": 1765710000}}
    out = parse([init, limit, result])
    assert out["confirmed_model"] == "claude-sonnet-x" and out["usage"]["cached_input_tokens"] == 7
    assert out["rate_limits"] == [{"window": "five_hour", "status": "allowed_warning", "used_percent": 82, "resets_at": 1765710000}]
    with pytest.raises(DirectProblem) as tools:
        parse([init | {"tools": ["Read"]}, result])
    assert tools.value.reason == "tools"
    with pytest.raises(DirectProblem) as billed:
        parse([init | {"apiKeySource": "ANTHROPIC_API_KEY"}, result])
    assert billed.value.reason == "sign_in"
    exhausted = result | {"subtype": "success", "is_error": True, "result": "Claude usage limit reached"}
    with pytest.raises(DirectProblem) as quota:
        parse([init, exhausted])
    assert quota.value.reason == "quota"
    with pytest.raises(DirectProblem) as cut:
        parse([init])  # no result: the turn did not finish
    assert cut.value.reason == "interrupted"
    args = arguments(SESSION, "sonnet", "high")
    assert args[args.index("--tools") + 1] == "" and "--strict-mcp-config" in args and args[-2:] == ["--resume", SESSION]
    with pytest.raises(DirectProblem):
        arguments("not-a-session", None, None)


def test_titles_and_legacy_agents():
    assert clean_title("t3: Add login") == "Add login" and clean_title("Task 4 - Split bill") == "Split bill"
    assert clean_title("[t2] Theme") == "Theme" and clean_title("T10. Polish") == "Polish"
    assert clean_title("Add t3 support") == "Add t3 support"
    legacy = {"status": "running", "manager_session": "m1", "tasks": [{"id": "t1", "status": "done", "session": "w1"}]}
    graph = agent_graph(legacy, 10.0)
    assert {a["id"]: a["reason"] for a in graph["agents"]} == {"m1": "legacy", "w1": "legacy"}
    assert graph["agents"][1]["parent"] == "m1" and graph["agents"][1]["state"] == "historical"


def test_claude_project_turn_runs_the_cli_without_tools(tmp_path, monkeypatch):
    import asyncio

    from claude_local import project_turn
    from test_phase2 import fake_cli

    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-inherit")
    script = (
        "assert 'ANTHROPIC_API_KEY' not in os.environ\n"
        "args = sys.argv[1:]\n"
        "assert args[args.index('--tools') + 1] == '' and args[args.index('--model') + 1] == 'sonnet'\n"
        "assert sys.stdin.read() == 'Review this'\n"
        f"print(json.dumps({{'type': 'system', 'subtype': 'init', 'session_id': {SESSION!r}, 'model': 'claude-x', "
        "'tools': [], 'mcp_servers': [], 'apiKeySource': 'none'}))\n"
        f"print(json.dumps({{'type': 'result', 'subtype': 'success', 'is_error': False, 'result': 'ok', "
        f"'session_id': {SESSION!r}, 'usage': {{'input_tokens': 3, 'output_tokens': 2}}, "
        "'modelUsage': {'claude-x': {'outputTokens': 2}}}))\n")
    cli = fake_cli(tmp_path, script.replace("assert 'ANTHROPIC_API_KEY' not in os.environ\n",
        "assert 'ANTHROPIC_API_KEY' not in os.environ and os.environ['DISABLE_AUTOUPDATER'] == '1'\n"))
    claude = tmp_path / "claude"
    cli.executable.rename(claude)
    from dataclasses import replace
    out = asyncio.run(project_turn(replace(cli, executable=claude), None, "sonnet", "low", "Review this"))
    assert out["text"] == "ok" and out["session"] == SESSION and out["usage"]["input_tokens"] == 3


def test_projects_on_different_providers_run_concurrently(tmp_path):
    import asyncio

    claude_done = asyncio.Event()

    class SlowCodex(ReviewingCodex):
        async def project_send(self, environment, session, model, prompt, remember):
            if "developer agent" in prompt:
                await asyncio.wait_for(claude_done.wait(), 5)  # holds the Codex lane until Claude has worked
            return await super().project_send(environment, session, model, prompt, remember)

    class SignalClaude(FakeClaude):
        async def project_send(self, *args, **kwargs):
            reply = await super().project_send(*args, **kwargs)
            claude_done.set()
            return reply

    path = str(tmp_path / "relay.db")
    codex, claude = SlowCodex(), SignalClaude()
    pilot = Autopilot(path, codex, FakeGitHub(), claude=claude, poll=0.01, backoff=0)
    with TestClient(create_app(path, KEY, owner_key=OWNER, autopilot=pilot)) as client:
        _, first = start(client, {"manager_review": "end"})
        wait_for(lambda: first()["tasks"] and first()["tasks"][0]["status"] == "working")  # Codex lane now held
        _, second = start(client, {"manager_review": "end", "team": "claude"})
        wait_for(lambda: claude.calls and first()["tasks"][0]["status"] != "todo")
        assert claude_done.is_set()


def test_team_list_round_trips_from_get(tmp_path):
    path = str(tmp_path / "relay.db")
    with TestClient(create_app(path, KEY, owner_key=OWNER, autopilot=Autopilot(path, FakeCodex(), FakeGitHub()))) as client:
        mine = {"id": "team-a1", "name": "Mine", "failover": "automatic",
                "agents": {"worker": {"provider": "claude", "model": "sonnet", "effort": "medium",
                                      "fallback": {"provider": "codex"}}}}
        saved = client.put("/projects/teams", headers=OWNER_AUTH, json={"teams": [mine], "default": "codex"}).json()
        custom = [t for t in saved["teams"] if not t["builtin"]]
        assert custom[0]["status"] == "experimental"
        # The Android client sends GET's entries (with builtin/status) back when it adds a team.
        again = client.put("/projects/teams", headers=OWNER_AUTH, json={"teams": custom + [mine | {"id": "team-b2"}],
                                                                        "default": "team-a1"})
        assert again.status_code == 200 and again.json()["default"] == "team-a1"
        assert client.put("/projects/teams", headers=OWNER_AUTH, json={"teams": [mine | {"agents": {
            "specialist": {"provider": "codex"}}}]}).status_code == 422
