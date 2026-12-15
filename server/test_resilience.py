import asyncio
import io
import json
import socket
import ssl
from urllib.error import HTTPError, URLError

from fastapi.testclient import TestClient

from autopilot import Autopilot, GitHub, GitHubError, same_model
from main import create_app
from test_autopilot import FakeCodex
from test_main import KEY, wait_for
from test_phase2 import OWNER, OWNER_AUTH
from test_repo_onboarding import RepoGitHub, create, finish


# ---- client --------------------------------------------------------------------------------------

class Script:
    """An opener that plays a list of outcomes: an exception or a JSON body."""
    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), []

    def open(self, request, timeout):
        self.calls.append(request.get_method())
        item = self.outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return io.BytesIO(json.dumps(item).encode())


def client(*outcomes):
    gh = GitHub("token")
    gh.opener, waits = Script(*outcomes), []

    async def sleep(seconds):
        waits.append(seconds)
    gh.sleep = sleep
    return gh, waits


def http(code, headers=None, message="x"):
    return HTTPError("https://api.github.com/x", code, "x", headers or {}, io.BytesIO(json.dumps({"message": message}).encode()))


def test_reads_retry_transient_failures_with_backoff_and_classify_them():
    gh, waits = client(URLError(socket.gaierror(-3, "Temporary failure in name resolution")),
                       URLError(TimeoutError("timed out")), {"ok": 1})
    assert asyncio.run(gh.call("GET", "/repos/o/r/git/blobs/abc")) == {"ok": 1}
    assert len(waits) == 2 and 1 <= waits[0] <= 2 and 2 <= waits[1] <= 3 and gh.retries == 1

    gh, _ = client(*[URLError(ssl.SSLError(1, "bad record"))] * 4)
    try:
        asyncio.run(gh.call("GET", "/repos/o/r"))
    except GitHubError as exc:
        assert exc.kind == "tls" and exc.transient and "GET /repos/o/r: tls failure" in str(exc)
    assert len(gh.opener.calls) == 4  # bounded

    gh, waits = client(URLError(ConnectionResetError(104, "Connection reset by peer")))
    try:
        asyncio.run(gh.call("POST", "/repos/o/r/git/refs", {}))
    except GitHubError as exc:
        assert exc.kind == "connection" and "connection reset" in str(exc)
    assert waits == [] and len(gh.opener.calls) == 1  # writes are reconciled by the engine, never blindly repeated


def test_rate_limits_follow_retry_after_and_long_waits_go_to_the_engine():
    gh, waits = client(http(429, {"Retry-After": "5"}), {"ok": 1})
    assert asyncio.run(gh.call("GET", "/repos/o/r")) == {"ok": 1} and waits == [5]
    gh, waits = client(http(403, {"X-RateLimit-Remaining": "0", "Retry-After": "120"}, "API rate limit exceeded"))
    try:
        asyncio.run(gh.call("GET", "/repos/o/r"))
    except GitHubError as exc:
        assert exc.kind == "rate_limit" and exc.retry_after == 120 and "wait 120 s" in str(exc)
    assert waits == []
    gh, _ = client(http(404))
    try:
        asyncio.run(gh.call("GET", "/repos/o/r"))
    except GitHubError as exc:
        assert not exc.transient and len(gh.opener.calls) == 1


def test_blobs_are_cached_by_repository_and_sha():
    import base64
    body = {"content": base64.b64encode(b"print(1)").decode()}
    gh, _ = client(body, body)
    item = {"mode": "100644", "size": 8, "sha": "e6c3"}
    assert asyncio.run(gh.source("Owner/Pegs", item)) == asyncio.run(gh.source("owner/pegs", item)) == "print(1)"
    assert len(gh.opener.calls) == 1
    asyncio.run(gh.source("owner/other", item))
    assert len(gh.opener.calls) == 2


# ---- engine --------------------------------------------------------------------------------------

class FlakyGitHub(RepoGitHub):
    """Fails chosen operations with a connection error a set number of times."""
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.fail = {}  # operation -> remaining failures
        self.lost_commit = False  # commit lands, but its answer is lost

    def trip(self, name):
        if self.fail.get(name, 0) > 0:
            self.fail[name] -= 1
            raise GitHubError(0, f"GitHub unreachable on GET {name}: connection failure, reset", f"GET {name}", "connection")

    async def snapshot(self, repo, sha):
        self.trip("snapshot")
        return await super().snapshot(repo, sha)

    async def commit_files(self, repo, branch, base, message, files, *, expected):
        if branch.startswith("agent/"):
            self.trip("commit")
        sha = await super().commit_files(repo, branch, base, message, files, expected=expected)
        if self.lost_commit and branch.startswith("agent/"):
            self.lost_commit = False
            raise GitHubError(0, "GitHub unreachable on POST /repos/owner/pegs/git/refs: timeout failure", "POST", "timeout")
        return sha


def relay(tmp_path, github, clock=None):
    path = str(tmp_path / "relay.db")
    codex = FakeCodex()
    codex.busy_once = False
    extra = {"clock": clock} if clock else {}
    pilot = Autopilot(path, codex, github, poll=0.01, backoff=0, **extra)
    return TestClient(create_app(path, KEY, owner_key=OWNER, autopilot=pilot)), pilot, codex


def developer_turns(codex):
    return [p for _, _, p in codex.prompts if "developer agent" in p and "CI build failed" not in p]


def test_read_outage_retries_automatically_and_keeps_progress(tmp_path):
    github = FlakyGitHub()
    github.fail["snapshot"] = 3
    client, pilot, codex = relay(tmp_path, github)
    with client:
        pid, project = create(client)
        finish(client, pid, project)
        final = project()
        assert all(t["status"] == "done" for t in final["tasks"]) and "recovery" not in final
        kinds = [e["text"] for e in final["events"] if e["kind"] == "github"]
        assert any("Retrying automatically" in k for k in kinds) and any("reachable again after 3" in k for k in kinds)
        assert not any(e["kind"] == "blocked" for e in final["events"])
        assert len(developer_turns(codex)) == 2  # no agent turn was repeated


def test_lost_write_answer_is_reconciled_not_repeated(tmp_path):
    github = FlakyGitHub()
    github.lost_commit = True  # the first task's commit lands but the relay never hears back
    client, _, codex = relay(tmp_path, github)
    with client:
        pid, project = create(client)
        finish(client, pid, project)
        final = project()
        assert all(t["status"] == "done" for t in final["tasks"]) and len(github.prs) == 2
        assert len(developer_turns(codex)) == 2
        assert any("reconciled the interrupted publication" in e["text"] for e in final["events"])
        assert sum(1 for c in github.commits if c[1].startswith("agent/t1")) == 1  # the commit was found, not redone


def test_failed_write_replays_the_stored_edits_without_a_new_turn(tmp_path):
    github = FlakyGitHub()
    github.fail["commit"] = 2  # the commit never lands twice
    client, _, codex = relay(tmp_path, github)
    with client:
        pid, project = create(client)
        finish(client, pid, project)
        assert all(t["status"] == "done" for t in project()["tasks"]) and len(developer_turns(codex)) == 2


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


def test_paused_and_owner_time_do_not_consume_the_development_budget(tmp_path):
    clock = Clock()
    pilot = Autopilot(str(tmp_path / "r.db"), FakeCodex(), RepoGitHub(), poll=0.01, backoff=0, clock=clock)
    pilot.initialize()
    project = {"id": "p1", "status": "running", "tasks": [], "created": clock.now, "max_hours": 1.0,
               "iterations": 0, "max_iterations": 10, "usage": {"seconds": 93.0}}
    pilot.save(project)

    def at(minutes, **change):
        clock.now += minutes * 60
        project.update(change)
        pilot.save(project)

    at(10, status="paused")               # 10 min orchestration
    at(60, status="running")              # an hour paused
    at(5, tasks=[{"id": "t1", "status": "ci"}])
    at(20, status="awaiting_approval")    # 20 min of CI
    at(30, status="running", tasks=[])    # 30 min waiting for the owner
    view = pilot.time_view(project)
    assert round(view["development"] / 60) == 35 and round(view["paused"] / 60) == 60 and round(view["owner"] / 60) == 30
    assert round(view["ci"] / 60) == 20 and view["agent_execution"] == 93.0 and round(view["lifetime"] / 60) == 125
    assert pilot.time_limit(project) is None  # 2 h 5 min of lifetime against a 1 h budget is fine
    at(25)
    reason = pilot.time_limit(project)
    assert reason.startswith("Development time budget reached: 1h 00m of 1 h") and "60m 00s paused" not in reason
    assert "1h 00m paused, 30m 00s waiting for you" in reason
    project["max_agent_minutes"], project["max_hours"] = 1.0, 3.0
    assert pilot.time_limit(project).startswith("Agent execution budget reached: 1m 33s of 1 min")


def test_older_projects_start_tracking_without_counting_earlier_time(tmp_path):
    clock = Clock()
    pilot = Autopilot(str(tmp_path / "r.db"), FakeCodex(), RepoGitHub(), poll=0.01, backoff=0, clock=clock)
    pilot.initialize()
    project = {"id": "p1", "status": "blocked", "tasks": [], "created": clock.now - 95 * 60, "max_hours": 1.0,
               "iterations": 0, "max_iterations": 10, "usage": {"seconds": 93.0}}
    pilot.save(project)
    view = pilot.time_view(project)
    assert view["development"] == 0 and round(view["untracked"] / 60) == 95 and pilot.time_limit(project) is None


def test_status_separates_ci_recovery_and_owner_waits(tmp_path):
    pilot = Autopilot(str(tmp_path / "r.db"), FakeCodex(), RepoGitHub(), poll=0.01, backoff=0)
    base = {"id": "p", "status": "running", "tasks": [{"id": "t1", "status": "ci", "pr": 4}], "approvals": []}
    assert pilot.activity(base)["kind"] == "ci" and pilot.activity(base)["label"] == "Waiting for CI"
    recovering = dict(base, recovery={"attempts": 2, "kind": "dns", "operation": "GET /x", "next_at": 5.0})
    assert pilot.activity(recovering) | {} == {"kind": "recovering", "label": "Reconnecting to GitHub",
                                               "detail": "dns failure on GET /x; automatic attempt 2", "next_at": 5.0}
    owner = dict(base, status="awaiting_approval", approvals=[{"status": "pending", "text": "Merge PR #4?"}])
    assert pilot.activity(owner)["label"] == "Waiting on you" and pilot.activity(owner)["detail"] == "Merge PR #4?"


def test_claude_running_another_model_holds_the_role(tmp_path):
    from test_multi_provider import start
    from test_provider_models import relay as model_relay
    client, pilot, _, claude = model_relay(tmp_path)
    original = claude.project_send

    async def opus_instead(environment, session, model, prompt, remember, effort=None):
        out = await original(environment, session, model, prompt, remember, effort=effort)
        return dict(out, configured_model="claude-opus-9", confirmed_model="claude-opus-9")
    claude.project_send = opus_instead
    with client:
        client.get("/projects/providers/claude/models", headers=OWNER_AUTH)
        pid, project = start(client, {"agents": {"worker": {"provider": "claude", "model": "haiku"}}})
        wait_for(lambda: project()["status"] == "blocked")
        assert "Claude ran claude-opus-9 although haiku (→ claude-haiku-9) was requested" in project()["reason"]
        turns = len(claude.calls)
        claude.project_send = original  # the owner switches nothing and accepts
        client.post(f"/projects/{pid}/control", headers=OWNER_AUTH, json={"action": "resume"})
        wait_for(lambda: project()["status"] in {"done", "blocked"})
        assert len(claude.calls) > turns
    assert same_model("claude-opus-9[1m]", "Claude-Opus-9") and same_model("claude-x-20260101", "claude-x")
