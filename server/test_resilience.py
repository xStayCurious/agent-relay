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


# ---- CI diagnostics with fine-grained tokens ------------------------------------------------------

LOG = ("2026-12-16T10:00:00.0000000Z ##[group]Run ./gradlew assembleDebug\n"
       "2026-12-16T10:00:01.0000000Z > Task :app:compileDebugKotlin\n"
       "2026-12-16T10:00:02.0000000Z e: Board.kt:12:5 Unresolved reference: peg\n"
       "2026-12-16T10:00:03.0000000Z ##[error]Process completed with exit code 1.\n")
RUN = {"id": 77, "run_attempt": 2}
JOBS = {"jobs": [{"id": 5, "name": "build", "conclusion": "failure", "head_sha": "a" * 40,
                  "steps": [{"name": "Checkout", "conclusion": "success"}, {"name": "Build", "conclusion": "failure"}]},
                 {"id": 6, "name": "lint", "conclusion": "success", "head_sha": "a" * 40}]}
CHECKS_403 = GitHubError(403, "GitHub 403 on GET /repos/owner/pegs/commits/a/check-runs: Resource not accessible by "
                              "personal access token", "GET", "http")


def diagnostics(responses, log=LOG):
    """A client whose API answers come from a path → outcome map; job logs redirect to signed storage."""
    gh, seen = GitHub("token"), []

    def call(method, path, body=None, redirect=False):
        seen.append(path)
        outcome = next(v for k, v in responses.items() if k in path)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome
    gh._call = call
    gh._download = lambda url: log if not isinstance(log, Exception) else (_ for _ in ()).throw(log)
    return gh, seen


def test_ci_notes_come_from_actions_jobs_and_logs_without_checks():
    gh, seen = diagnostics({"/attempts/2/jobs": JOBS, "/jobs/5/logs": {"location": "https://logs.example/5"},
                            "/check-runs": CHECKS_403})
    notes = asyncio.run(gh.failure_notes("owner/pegs", "a" * 40, RUN))
    assert "Job build failure at step Build." in notes and "Board.kt:12:5 Unresolved reference: peg" in notes
    assert "Process completed with exit code 1." in notes and "lint" not in notes
    assert not any("check-runs" in p for p in seen) and "unavailable" not in notes


def test_ci_notes_degrade_without_raising_or_implying_success():
    gh, seen = diagnostics({"/attempts/2/jobs": JOBS, "/jobs/5/logs": GitHubError(410, "GitHub 410", "GET", "http"),
                            "/check-runs": CHECKS_403}, log=None)
    notes = asyncio.run(gh.failure_notes("owner/pegs", "a" * 40, RUN))
    assert "Job build failure at step Build." in notes and "log of build (410)" in notes
    assert "No failure details could be read" in notes and "pass" not in notes.lower()
    assert "owner/pegs" in gh.no_checks  # the expected fine-grained 403 is remembered, not reported as a fault
    seen.clear()
    asyncio.run(gh.failure_notes("owner/pegs", "a" * 40, RUN))
    assert not any("check-runs" in p for p in seen)
    gh, _ = diagnostics({"/jobs": GitHubError(0, "x", "GET", "timeout"), "/check-runs": CHECKS_403})
    assert "job list (timeout)" in asyncio.run(gh.failure_notes("owner/pegs", "a" * 40, RUN))


def test_job_logs_are_fetched_from_the_redirect_without_the_token(monkeypatch):
    import autopilot
    sent = []

    class Opener:
        def open(self, request, timeout):
            sent.append(request)
            return io.BytesIO(("x" * (autopilot.LOG_TAIL_BYTES + 10) + LOG).encode())
    monkeypatch.setattr(autopilot, "build_opener", lambda *a: Opener())
    gh, _ = client(http(302, {"Location": "https://pipelines.example/log?sig=1"}))
    text = asyncio.run(gh.job_log("owner/pegs", 5))
    assert text.endswith("exit code 1.\n") and len(text) <= autopilot.LOG_TAIL_BYTES
    assert sent[0].full_url.startswith("https://pipelines.example/") and not sent[0].has_header("Authorization")
    assert gh.opener.calls == ["GET"]
    gh, _ = client(http(302, {"Location": "http://pipelines.example/log"}))
    try:
        asyncio.run(gh.job_log("owner/pegs", 5))
        assert False
    except GitHubError as exc:
        assert "not HTTPS" in str(exc)


class FailOnceGitHub(RepoGitHub):
    """The first build of t1 fails."""
    async def commit_files(self, repo, branch, base, message, files, *, expected):
        sha = await super().commit_files(repo, branch, base, message, files, expected=expected)
        if branch.startswith("agent/t1") and not getattr(self, "failed_once", False):
            self.failed_once = True
            self.runs_by_sha[sha][0]["conclusion"] = "failure"
        return sha


class OldRelayGitHub(FailOnceGitHub):
    """Fails CI notes the way the earlier relay did with a fine-grained token."""
    async def failure_notes(self, repo, sha, run=None):
        raise GitHubError(403, f"GitHub 403 on GET /repos/{repo}/commits/{sha}/check-runs: Resource not accessible "
                               "by personal access token (the token needs: checks=read)", "GET", "http")


def test_projects_blocked_by_the_checks_api_resume_on_upgrade_without_repeating_work(tmp_path):
    old = OldRelayGitHub()
    client, _, codex = relay(tmp_path, old)
    with client:
        pid, project = create(client)
        wait_for(lambda: project()["status"] == "awaiting_approval")
        a = next(a for a in project()["approvals"] if a["status"] == "pending")
        client.post(f"/projects/{pid}/approvals/{a['id']}", headers=OWNER_AUTH, json={"decision": "approve"})
        wait_for(lambda: project()["status"] == "blocked")
        blocked = project()
        assert "check-runs" in blocked["reason"]
        assert next(t for t in blocked["tasks"] if t["id"] == "t1")["ci_attempts"] == 1
        client.post(f"/projects/{pid}/control", headers=OWNER_AUTH, json={"action": "resume"})  # the owner tried Resume
        wait_for(lambda: sum(e["kind"] == "blocked" for e in project()["events"]) == 2)
        turns = len(developer_turns(codex))
    import sqlite3
    with sqlite3.connect(tmp_path / "relay.db") as db:  # the earlier relay counted the run at every block
        data = json.loads(db.execute("SELECT data FROM autopilot_projects WHERE id=?", (pid,)).fetchone()[0])
        t1 = next(t for t in data["tasks"] if t["id"] == "t1")
        t1["ci_attempts"], t1["failures"] = 2, 2
        t1.pop("ci_counted")
        db.execute("UPDATE autopilot_projects SET data=? WHERE id=?", (json.dumps(data), pid))
    new = FailOnceGitHub()
    new.__dict__.update({k: v for k, v in old.__dict__.items()})  # the same repository state on GitHub
    client, _, codex2 = relay(tmp_path, new)
    with client:
        project = lambda: client.get(f"/projects/{pid}", headers=OWNER_AUTH).json()
        wait_for(lambda: project()["status"] == "done")
        final = project()
        t1 = next(t for t in final["tasks"] if t["id"] == "t1")
        assert t1["ci_attempts"] == 1  # the failed run was counted once across the upgrade
        assert any("Resumed automatically: CI diagnostics" in e["text"] for e in final["events"])
        assert len(developer_turns(codex2)) == 2 - turns  # only the work that had not run yet
