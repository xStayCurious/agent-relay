import base64
import json

from fastapi.testclient import TestClient

from autopilot import Autopilot, GitHub, WORKFLOW, connect, extract_json, workflow
from dispatch_contract import NotSubmitted
from main import create_app
from test_main import AUTH, KEY, wait_for
from test_phase2 import OWNER, OWNER_AUTH

PLAN = {"repo_name": "Tip Calc", "summary": "Tip calculator", "platform": "Android", "stack": "Kotlin",
        "build": "android", "milestones": ["MVP"],
        "tasks": [{"title": "Scaffold", "objective": "Create app", "acceptance": "Builds", "milestone": 1},
                  {"title": "Split bill", "objective": "Add split", "depends_on": ["t1"], "acceptance": "Works", "milestone": 1}]}


class FakeCodex:
    def __init__(self):
        self.prompts, self.busy_once, self.ci_fixed = [], True, False

    async def project_send(self, environment, session, model, prompt, remember):
        assert len(prompt) <= 32768
        self.prompts.append((environment, session, prompt))
        if "clarifying questions" in prompt:
            if self.busy_once:  # the role being busy must only delay, never fail
                self.busy_once = False
                raise NotSubmitted("busy")
            remember("11111111-1111-4111-8111-111111111111")
            return {"text": '{"questions": ["Which currency?"]}'}
        if "Propose the development plan" in prompt:
            assert "Owner answers: Euro" in prompt or "No clarification needed" in prompt
            return {"text": "Here you go:\n```json\n" + json.dumps(PLAN) + "\n```"}
        if "developer agent" in prompt and "CI build failed" not in prompt:
            assert environment is None
            name = "Split" if "Split bill" in prompt else "Main"
            return {"text": json.dumps({"summary": f"Added {name}", "more": False,
                                        "files": [{"path": f"app/{name}.kt", "content": "class X"}]}),
                    "session": f"2222222{len(self.prompts) % 10}-2222-4222-8222-222222222222"}
        if "CI build failed" in prompt:
            self.ci_fixed = True
            return {"text": json.dumps({"summary": "Fixed", "edits": [{"path": "app/Main.kt", "old": "X", "new": "Y"}]})}
        if "Decide what comes next" in prompt:
            return {"text": '{"add_tasks": [], "done": false, "note": "On track"}'}
        raise AssertionError(prompt)


class FakeGitHub(GitHub):
    info = {"id": 11, "full_name": "owner/tip-calc", "default_branch": "main", "private": True}
    def __init__(self):
        self.repos, self.commits, self.prs, self.merged, self.runs_by_sha = [], [], {}, [], {}

    async def login(self):
        return "owner"

    async def create_repo(self, owner, name, private, description):
        self.repos.append((owner, name, private))
        return self.info

    async def snapshot(self, repo, sha):
        return {p: {"mode": "100644", "size": 7} for _, _, paths in self.commits for p in paths}

    async def source(self, repo, item):
        return "class X"

    async def commit_files(self, repo, branch, base, message, files, *, expected):
        self.message, self.expected = message, expected
        sha = f"{len(self.commits):040x}"
        self.commits.append((repo, branch, [f["path"] for f in files]))
        # first build of the scaffold fails once; everything else passes
        failing = branch.startswith("agent/t1") and not any(c[1] == branch for c in self.commits[:-1])
        self.runs_by_sha[sha] = [{"id": len(self.commits), "status": "completed", "event": "push", "path": WORKFLOW,
                                  "head_sha": sha, "head_branch": branch, "head_repository": self.info, "run_attempt": 1,
                                  "conclusion": "failure" if failing else "success", "html_url": "https://x"}]
        return sha

    async def call(self, method, path, body=None):
        if path in {"/repos/owner/tip-calc", "/repos/owner/tool"}:
            return dict(self.info, full_name=path[7:])
        if "/git/ref/heads/" in path:
            branch = path.split("/heads/")[1]
            found = next((f"{i:040x}" for i in reversed(range(len(self.commits))) if self.commits[i][1] == branch), None)
            if found is None and branch.startswith("agent/"):
                from autopilot import GitHubError
                raise GitHubError(404, f"GitHub 404 on GET {path}: Not Found", f"GET {path}")
            return {"object": {"sha": found or "f"*40}}
        if "/actions/workflows" in path:
            return {"workflows": [{"path": WORKFLOW, "name": "Build", "state": "active"}]}
        if "/contents/" in path:
            return {"type":"file", "sha":"a"*40, "content": base64.b64encode(workflow("python").encode()).decode()}
        if "/commits/" in path:
            return {"parents":[{"sha":self.expected}], "commit":{"message":self.message},
                    "files":[{"filename":"app/Main.kt","status":"added"}]}
        if method == "GET" and "/pulls/" in path:
            branch = self.prs[int(path.split("/")[-1])]["head"]
            return {"state":"open", "head":{"repo":self.info,"ref":branch,"sha":await self.head("x",branch)},
                    "base":{"repo":self.info,"ref":"main","sha":await self.head("x","main")}}
        if path.endswith("/issues"):
            return {"number": 7}
        if path.endswith("/pulls"):
            number = len(self.prs) + 1
            self.prs[number] = body
            return {"number": number}
        if "/merge" in path:
            assert body["sha"] in self.runs_by_sha
            self.merged.append(path)
            return {"merged": True}
        return {}

    async def runs(self, repo, sha):
        return self.runs_by_sha.get(sha, [])

    async def artifacts(self, repo, run_id):
        return [{"id": 9, "name": "app-debug", "size_in_bytes": 10, "expired":False,
                 "workflow_run":{"id":run_id,"head_sha":f"{run_id-1:040x}", "repository_id":11}}]

    async def failure_notes(self, repo, sha, run=None):
        return "Main.kt:1 Unresolved reference"


def test_extract_json_tolerates_prose_and_fences():
    assert extract_json('Sure:\n```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('prefix {"b": [1]} suffix') == {"b": [1]}


def test_autopilot_runs_idea_to_merged_build_with_owner_gates(tmp_path):
    path = str(tmp_path / "relay.db")
    codex, github = FakeCodex(), FakeGitHub()
    pilot = Autopilot(path, codex, github, poll=0.01, backoff=0)
    with TestClient(create_app(path, KEY, owner_key=OWNER, autopilot=pilot)) as client:
        assert client.post("/projects", headers=AUTH, json={"idea": "Tip calculator"}).status_code == 403
        created = client.post("/projects", headers=OWNER_AUTH, json={
            "idea": "Android tip calculator", "max_iterations": 6, "autonomy": "milestones"}).json()
        pid = created["id"]

        def project():
            return client.get(f"/projects/{pid}", headers=OWNER_AUTH).json()

        wait_for(lambda: project()["status"] == "answering")
        assert project()["questions"] == ["Which currency?"]
        assert client.post(f"/projects/{pid}/answers", headers=OWNER_AUTH, json={"answers": "Euro"}).status_code == 202

        wait_for(lambda: project()["status"] == "awaiting_approval")
        approval = project()["approvals"][0]
        assert approval["kind"] == "create_repo" and github.repos == []  # nothing created before approval
        client.post(f"/projects/{pid}/approvals/{approval['id']}", headers=OWNER_AUTH, json={"decision": "approve"})

        wait_for(lambda: project()["status"] == "done")
        final = project()
        assert [t["status"] for t in final["tasks"]] == ["done", "done"]
        assert github.repos == [("owner", "tip-calc", True)]
        assert codex.ci_fixed and len(github.merged) == 2
        assert final["builds"][0]["artifacts"][0]["url"].endswith("/artifacts/9")
        assert all("../escape" not in paths for _, _, paths in github.commits)
        assert final["iterations"] == 3  # two tasks plus one CI fix, within the limit
        build = final["builds"][0]
        check = {k: build[k] for k in ("run", "attempt", "sha")}
        url = f"/projects/{pid}/acceptance"
        assert client.post(url, headers=AUTH, json=check).status_code == 403
        assert client.post(url, headers=OWNER_AUTH, json=check | {"attempt": 99}).status_code == 409
        assert client.post(url, headers=OWNER_AUTH, json=check).status_code == 202
        wait_for(lambda: project()["builds"][0].get("owner_accepted_at"))


def test_autopilot_pause_is_applied_between_steps_and_limits_stop_work(tmp_path):
    path = str(tmp_path / "relay.db")
    codex, github = FakeCodex(), FakeGitHub()
    pilot = Autopilot(path, codex, github, poll=0.01, backoff=0)
    with TestClient(create_app(path, KEY, owner_key=OWNER, autopilot=pilot)) as client:
        pid = client.post("/projects", headers=OWNER_AUTH, json={
            "idea": "Tool", "planning": "immediate", "max_iterations": 1,
            "repository": "owner/tool", "mode": "feature"}).json()["id"]

        def project():
            return client.get(f"/projects/{pid}", headers=OWNER_AUTH).json()

        wait_for(lambda: project()["status"] == "awaiting_approval")
        approval = project()["approvals"][0]
        client.post(f"/projects/{pid}/approvals/{approval['id']}", headers=OWNER_AUTH, json={"decision": "approve"})
        wait_for(lambda: project()["status"] == "paused")
        assert "limit" in project()["reason"].lower()
        client.post(f"/projects/{pid}/control", headers=OWNER_AUTH, json={"action": "stop"})
        wait_for(lambda: project()["status"] == "stopped")


class FlakyCodex(FakeCodex):
    """First task turn returns prose, the second is lost in flight; the owner then retries."""
    def __init__(self):
        super().__init__()
        self.busy_once, self.task_turns = False, 0

    async def project_send(self, environment, session, model, prompt, remember):
        if "developer agent" in prompt and "CI build failed" not in prompt and "Split bill" not in prompt:
            self.task_turns += 1
            if self.task_turns == 1:
                return {"text": "I could not finish, sorry."}
            if self.task_turns == 2:
                from dispatch_contract import SubmissionUncertain
                raise SubmissionUncertain("lost")
        return await super().project_send(environment, session, model, prompt, remember)


def test_bad_reply_retries_and_owner_resolves_interrupted_turn(tmp_path):
    path = str(tmp_path / "relay.db")
    codex, github = FlakyCodex(), FakeGitHub()
    pilot = Autopilot(path, codex, github, poll=0.01, backoff=0)
    with TestClient(create_app(path, KEY, owner_key=OWNER, autopilot=pilot)) as client:
        pid = client.post("/projects", headers=OWNER_AUTH, json={
            "idea": "Tip", "planning": "immediate", "autonomy": "autonomous", "max_iterations": 10}).json()["id"]

        def project():
            return client.get(f"/projects/{pid}", headers=OWNER_AUTH).json()

        wait_for(lambda: project()["status"] == "awaiting_approval")
        client.post(f"/projects/{pid}/approvals/{project()['approvals'][0]['id']}", headers=OWNER_AUTH,
                    json={"decision": "approve"})
        wait_for(lambda: project()["status"] == "uncertain")
        frozen = project()
        assert frozen["flight"]["operation"] == "cloud turn" and codex.task_turns == 2
        assert github.commits[1:] == []  # the prose reply wrote nothing and did not freeze the project
        assert client.post(f"/projects/{pid}/control", headers=OWNER_AUTH, json={"action": "resume"}).status_code == 409
        assert client.post(f"/projects/{pid}/feedback", headers=OWNER_AUTH, json={"text": "x"}).status_code == 409
        assert client.post(f"/projects/{pid}/control", headers=OWNER_AUTH, json={"action": "retry"}).status_code == 202
        wait_for(lambda: project()["status"] == "done")
        assert [t["status"] for t in project()["tasks"]] == ["done", "done"]


def test_restart_freezes_in_flight_work_and_unknown_dependencies_are_dropped(tmp_path):
    path = str(tmp_path / "relay.db")
    pilot = Autopilot(path, None)
    pilot.initialize()
    project = {"id": "p1", "status": "running", "tasks": [], "flight": {"operation": "merge PR #1"}}
    pilot.save(project)
    Autopilot(path, None).initialize()
    frozen = pilot.load("p1")
    assert frozen["status"] == "uncertain" and frozen["frozen_from"] == "running"
    frozen["tasks"] = [{"id": "t1", "status": "merging", "pr": 1, "sha": "a"}]
    pilot.resolve(frozen, "skip")
    assert frozen["status"] == "running" and "flight" not in frozen and frozen["tasks"][0]["status"] == "skipped"
    assert Autopilot.known(frozen, ["t1", "t9", 3], "t1") == ["t1"]
    assert Autopilot.known(frozen, None, "t1") == ["t1"]


def test_verify_commit_rejects_foreign_provenance():
    import asyncio
    import pytest
    sha, parent = "b" * 40, "c" * 40
    good = {"parents": [{"sha": parent}], "commit": {"message": "Task\n\nAgentRelay-m1"},
            "files": [{"filename": "app/Main.kt", "status": "modified"}]}
    bad = [{"parents": [{"sha": "d" * 40}]}, {"commit": {"message": "Task AgentRelay-m1 inline"}},
           {"files": [{"filename": "app/Main.kt", "status": "removed"}]},
           {"files": [{"filename": ".github/workflows/build.yml", "status": "modified"}]}]

    class Repo(GitHub):
        def __init__(self, commit, workflow="a" * 40):
            self.commit, self.workflow = commit, workflow

        async def call(self, method, path, body=None):
            if "/git/ref/heads/" in path:
                return {"object": {"sha": sha}}
            if "/contents/" in path:
                return {"type": "file", "sha": self.workflow}
            return self.commit

    project = {"repository": "owner/tool", "workflow": "a" * 40}
    task = {"branch": "agent/t1-x", "previous": parent, "marker": "AgentRelay-m1"}
    asyncio.run(Repo(good).verify_commit(project, task, sha))
    for change in bad:
        with pytest.raises(ValueError):
            asyncio.run(Repo(good | change).verify_commit(project, task, sha))
    with pytest.raises(ValueError):
        asyncio.run(Repo(good, workflow="e" * 40).verify_commit(project, task, sha))
    with pytest.raises(ValueError):
        asyncio.run(Repo(good).verify_commit(project, task, "f" * 40))


class MeteredCodex(FakeCodex):
    """Reports thread-cumulative usage like the pinned CLI and records which model each turn requested."""
    def __init__(self):
        super().__init__()
        self.busy_once, self.calls, self.totals = False, [], {}

    async def project_send(self, environment, session, model, prompt, remember):
        self.calls.append({"session": session, "model": model, "prompt": prompt})
        outcome = await super().project_send(environment, session, model, prompt, remember)
        thread = outcome.get("session") or session or f"3333333{len(self.calls) % 10}-3333-4333-8333-333333333333"
        before = self.totals.get(thread, 0)
        self.totals[thread] = before + 1000
        usage = {"input_tokens": self.totals[thread], "cached_input_tokens": 0, "output_tokens": self.totals[thread] // 10}
        rerouted = {"from": model, "to": "gpt-fallback"} if model == "gpt-busy" else None
        return outcome | {"session": thread, "usage": usage, "rerouted": rerouted}

    async def discover(self, operation, **_):
        assert operation == "limits"
        return {"limits": {"primary": {"windows": [{"window": "primary", "used_percent": 95}]}, "by_limit": []}}


def test_role_models_usage_escalation_and_budgets(tmp_path):
    path = str(tmp_path / "relay.db")
    codex, github = MeteredCodex(), FakeGitHub()
    pilot = Autopilot(path, codex, github, poll=0.01, backoff=0)
    with TestClient(create_app(path, KEY, owner_key=OWNER, autopilot=pilot)) as client:
        settings = client.post("/projects/settings", headers=OWNER_AUTH, json={
            "models": {"manager": "gpt-plan", "worker": "gpt-small", "troubleshooter": "gpt-fix", "reviewer": None},
            "efforts": {"worker": "high"}, "escalation": {"after": 1, "model": "gpt-large"}}).json()
        assert settings["capabilities"]["reasoning_effort"] is False
        pid = client.post("/projects", headers=OWNER_AUTH, json={
            "idea": "Tip", "planning": "immediate", "autonomy": "autonomous", "max_iterations": 10,
            "config": {"models": {"manager": "gpt-busy", "worker": None, "troubleshooter": None, "reviewer": None}}}).json()["id"]

        def project():
            return client.get(f"/projects/{pid}", headers=OWNER_AUTH).json()

        wait_for(lambda: project()["status"] == "awaiting_approval")
        assert codex.calls[0]["model"] == "gpt-busy"  # project setting beats the global manager default
        client.post(f"/projects/{pid}/approvals/{project()['approvals'][0]['id']}", headers=OWNER_AUTH,
                    json={"decision": "approve"})
        wait_for(lambda: project()["status"] == "done")
        work = [c for c in codex.calls if "developer agent" in c["prompt"]]
        assert work[0]["model"] == "gpt-small" and work[0]["session"] is None
        # the CI fix escalates (one failure) and cannot resume the gpt-small thread, so it starts a new one
        assert work[1]["model"] == "gpt-large" and work[1]["session"] is None and "Earlier attempt" in work[1]["prompt"]
        activity = client.get(f"/projects/{pid}/activity", headers=OWNER_AUTH).json()
        turns = activity["turns"]
        assert {t["model_source"] for t in turns} >= {"project", "global", "escalation"}
        worker = next(t for t in turns if t["role"] == "worker")
        assert worker["requested_effort"] == "high" and worker["effort_applied"] is False
        assert worker["usage"]["input_tokens"] == 1000 and worker["confirmed_model"] is None
        manager = [t for t in turns if t["role"] == "manager"]
        assert manager[-1]["confirmed_model"] == "gpt-fallback"
        resumed = [t for t in manager if not t["new_thread"]]
        assert all(t["usage"]["input_tokens"] == 1000 for t in resumed)  # differences of thread totals
        assert activity["usage"]["turns"] == len(turns) and activity["usage"]["reported_turns"] == len(turns)
        assert project()["tasks"][0]["agent"]["role"] in {"worker", "troubleshooter"}
        threads = activity["threads"]
        workers = [t for t in threads.values() if t["role"] != "manager"]
        assert workers and all(t["parent"] for t in workers) and all(t["turns"] >= 1 for t in threads.values())
        events = project()["events"]
        assert any(e["task"] == "t1" and e["severity"] == "success" for e in events)
        assert any(e["severity"] == "error" and e["task"] == "t1" for e in events)  # the failed first CI run

        # Changing the manager model on an existing project starts a new manager thread with a summary.
        assert client.post(f"/projects/{pid}/policy", headers=OWNER_AUTH, json={
            "models": {"manager": "gpt-new"}, "budgets": {"max_turns": len(turns) + 1, "quota_pause_percent": 90}}).status_code == 202
        client.post(f"/projects/{pid}/feedback", headers=OWNER_AUTH, json={"text": "Add a dark theme"})
        wait_for(lambda: project()["status"] == "paused")
        assert "subscription usage is at 95%" in project()["reason"]
        assert client.get("/projects/usage", headers=OWNER_AUTH).json()["limits"]["available"] is True


def test_cli_usage_and_reroute_parsing():
    from codex_cli import REROUTE, thread_usage
    from role_ipc import rate_limits
    assert thread_usage({"input_tokens": 5, "output_tokens": 2, "x": 9}) == {"input_tokens": 5, "output_tokens": 2}
    assert thread_usage({"input_tokens": 0, "output_tokens": 0}) is None  # zeros mean not reported
    assert REROUTE.match("model rerouted: gpt-a -> gpt-b (Overloaded)").groups() == ("gpt-a", "gpt-b")
    view = rate_limits({"rateLimits": {"planType": "plus", "primary": {"usedPercent": 40, "windowDurationMins": 300,
                                                                     "resetsAt": 1}, "credits": {"hasCredits": False}},
                        "rateLimitsByLimitId": {"codex": {"secondary": {"usedPercent": 70}}}})
    assert view["primary"]["windows"][0] == {"window": "primary", "used_percent": 40, "window_minutes": 300, "resets_at": 1}
    assert view["by_limit"][0]["windows"][0]["used_percent"] == 70 and view["primary"]["plan"] == "plus"


def test_legacy_record_and_stale_queued_acceptance(tmp_path):
    pilot = Autopilot(str(tmp_path / "relay.db"), None)
    pilot.initialize()
    receipt = {"run": 42, "attempt": 1, "sha": "a" * 40}
    old = receipt | {"task": "t1", "artifacts": [{"name": "debug", "url": "https://example.org/artifact"}]}
    task = {"id": "t1", "title": "Launcher", "status": "done", "run": 42, "run_attempt": 1, "sha": receipt["sha"]}
    pilot.save({"id": "p1", "status": "done", "tasks": [task], "builds": [old]})
    pilot.initialize()
    state = pilot.load("p1")
    assert state["builds"] == [old]
    pilot.apply_acceptance(state, receipt)
    assert state["builds"][0]["owner_accepted_at"]
    assert "functional_evidence" not in state["builds"][0]
    state["builds"] = [old]
    pilot.check(state, "acceptance", receipt)
    with connect(pilot.path) as db:
        db.execute("INSERT INTO autopilot_commands(project,kind,body) VALUES (?,?,?)",
                   ("p1", "acceptance", json.dumps(receipt)))
    state["tasks"][0]["run_attempt"] = 2
    pilot.save(state)
    pilot.apply_commands()
    assert pilot.load("p1")["builds"] == [old]
    with connect(pilot.path) as db:
        assert db.execute("SELECT count(*) FROM autopilot_commands").fetchone() == (0,)
