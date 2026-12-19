"""Regression: owner feedback starved by a repeatedly failing task (Pegs and Jokers t17)."""
import json
import sqlite3

from test_autopilot import FakeCodex
from test_main import wait_for
from test_phase2 import OWNER_AUTH
from test_repo_onboarding import RepoGitHub, create, finish
from test_resilience import relay as base_relay


class StubbornCodex(FakeCodex):
    """The worker cannot do t2 ("Split bill") until the owner's guidance reaches it; the manager can split it."""
    def __init__(self):
        super().__init__()
        self.busy_once = False

    async def project_send(self, environment, session, model, prompt, remember):
        if "developer agent" in prompt and "Task t2:" in prompt and "Owner guidance" not in prompt:
            self.prompts.append((environment, session, prompt))
            return {"text": "I could not find where the bill is computed."}
        if "developer agent" in prompt and "CI build failed" not in prompt:
            self.prompts.append((environment, session, prompt))
            tid = prompt.split("\nTask ", 1)[1].split(":", 1)[0]
            return {"text": json.dumps({"summary": f"Did {tid}", "files": [{"path": f"app/{tid.upper()}.kt", "content": "class X"}]}),
                    "session": "22222222-2222-4222-8222-22222222222" + tid[-1]}
        if "could not be completed" in prompt:
            self.prompts.append((environment, session, prompt))
            return {"text": json.dumps({"diagnosis": "Too large for one change.", "tasks": [
                {"title": "Bill model", "objective": "Add the bill model", "acceptance": "Builds"},
                {"title": "Split screen", "objective": "Add the split screen", "acceptance": "Works"}]})}
        return await super().project_send(environment, session, model, prompt, remember)


def relay(path, github):
    client, pilot, _ = base_relay(path, github)
    pilot.codex = pilot.clients["codex"] = StubbornCodex()
    return client, pilot, pilot.codex


def started(codex):
    """Developer turns in order, by task ID."""
    return [p.split("\nTask ", 1)[1].split(":", 1)[0] for _, _, p in codex.prompts if "developer agent" in p]


def blocked_on_t2(client, pid, project):
    wait_for(lambda: project()["status"] in {"awaiting_approval", "blocked"})
    for a in project()["approvals"]:
        if a["status"] == "pending":
            client.post(f"/projects/{pid}/approvals/{a['id']}", headers=OWNER_AUTH, json={"decision": "approve"})
    wait_for(lambda: project()["status"] == "blocked")
    return project()


def control(client, pid, **body):
    return client.post(f"/projects/{pid}/control", headers=OWNER_AUTH, json=body)


def test_feedback_runs_before_a_failed_task_and_can_amend_it(tmp_path):
    github = RepoGitHub()
    client, _, codex = relay(tmp_path, github)
    with client:
        pid, project = create(client)
        stuck = blocked_on_t2(client, pid, project)
        t2 = next(t for t in stuck["tasks"] if t["id"] == "t2")
        # An identical unusable reply is not repeated a third time, and the exact reason is shown.
        assert t2["status"] == "failed" and started(codex) == ["t1", "t2", "t2"]
        assert stuck["reason"].startswith("t2 Split bill failed: the worker repeated an identical unusable reply")
        assert stuck["blocked_task"] == "t2" and stuck["next"]["task"] == "t2" and stuck["next"]["state"] == "blocked"
        assert control(client, pid, action="retry").status_code == 409  # a task must be named outside inspection

        # The reported sequence: feedback queued, then Resume. Feedback must run first.
        client.post(f"/projects/{pid}/feedback", headers=OWNER_AUTH, json={"text": "Keep the scoreboard on one screen"})
        control(client, pid, action="resume")
        wait_for(lambda: project()["status"] == "blocked" and len(started(codex)) >= 5)
        after = project()
        feedback = next(t for t in after["tasks"] if t.get("feedback"))
        assert started(codex)[3] == feedback["id"] and feedback["status"] == "done"
        retry = [p for _, _, p in codex.prompts if "Task t2:" in p][-1]
        assert "Earlier attempts at this task failed" in retry and "unusable worker reply" in retry

        # Address feedback on the failed task: its next attempt carries the guidance and succeeds.
        r = client.post(f"/projects/{pid}/feedback", headers=OWNER_AUTH,
                        json={"text": "The bill total lives in Score.kt", "task": "t2"})
        assert r.status_code == 202
        wait_for(lambda: project()["status"] == "done")
        final = project()
        assert [t["status"] for t in final["tasks"]] == ["done", "done", "done"]
        assert started(codex).count("t1") == 1  # completed work was never repeated
        t2 = next(t for t in final["tasks"] if t["id"] == "t2")
        assert t2["guidance"] == ["The bill total lives in Score.kt"] and len(t2["history"]) >= 2


def test_replan_splits_a_failed_task_and_skip_releases_dependents(tmp_path):
    github = RepoGitHub()
    client, _, codex = relay(tmp_path, github)
    with client:
        pid, project = create(client)
        blocked_on_t2(client, pid, project)
        assert control(client, pid, action="replan", task="t1").status_code == 409  # only failed tasks
        control(client, pid, action="replan", task="t2")
        wait_for(lambda: project()["status"] == "done")
        tasks = {t["id"]: t for t in project()["tasks"]}
        assert tasks["t2"]["status"] == "superseded" and tasks["t2"]["superseded_by"] == ["t3", "t4"]
        assert tasks["t3"]["depends_on"] == ["t1"] and tasks["t4"]["depends_on"] == ["t3"]
        assert tasks["t3"]["status"] == tasks["t4"]["status"] == "done"
        assert "Earlier attempts" in next(p for _, _, p in codex.prompts if "could not be completed" in p)

    (tmp_path / "skip").mkdir()
    client, _, codex = relay(tmp_path / "skip", RepoGitHub())
    with client:
        pid, project = create(client)
        blocked_on_t2(client, pid, project)
        control(client, pid, action="skip", task="t2")
        wait_for(lambda: project()["status"] == "done")
        assert next(t for t in project()["tasks"] if t["id"] == "t2")["skipped_by"] == "owner"


def test_a_project_stuck_by_the_earlier_relay_recovers_with_its_queued_feedback(tmp_path):
    github = RepoGitHub()
    client, _, codex = relay(tmp_path, github)
    with client:
        pid, project = create(client)
        blocked_on_t2(client, pid, project)
    # Rewrite the stored project the way the earlier relay left Pegs and Jokers: t2 failed without a diagnosis,
    # paused, and the owner's feedback queued as a pending task behind it.
    with sqlite3.connect(tmp_path / "relay.db") as db:
        data = json.loads(db.execute("SELECT data FROM autopilot_projects WHERE id=?", (pid,)).fetchone()[0])
        t2 = data["tasks"][1]
        t2.pop("history"), t2.pop("last_failure"), data.pop("blocked_task")
        data["tasks"].append({"id": "t3", "title": "Owner feedback: Use larger pegs", "objective": "Use larger pegs",
                              "acceptance": "Addressed", "milestone": 1, "status": "todo", "attempts": 0, "ci_attempts": 0,
                              "session": None, "branch": None, "pr": None, "sha": None, "issue": None, "summary": "",
                              "started": None, "depends_on": [], "feedback": True})
        data["next_task"] = 4
        data.update(status="paused", reason="t2 returned no usable change after 3 attempts. Give feedback or resume to retry.")
        db.execute("UPDATE autopilot_projects SET data=? WHERE id=?", (json.dumps(data), pid))
    turns = len(started(codex))
    client, _, codex = relay(tmp_path, github)
    with client:
        project = lambda: client.get(f"/projects/{pid}", headers=OWNER_AUTH).json()
        restored = project()
        t2 = next(t for t in restored["tasks"] if t["id"] == "t2")
        assert restored["status"] == "blocked" and restored["blocked_task"] == "t2"
        assert "unusable worker reply" in restored["reason"] and t2["history"][-1]["restored"]
        assert codex.prompts == []  # nothing ran on upgrade
        control(client, pid, action="retry", task="t2")
        wait_for(lambda: project()["status"] == "blocked" and len(started(codex)) >= 2)
        tasks = {t["id"]: t for t in project()["tasks"]}
        assert started(codex)[:2] == ["t3", "t2"] and tasks["t3"]["status"] == "done" and tasks["t1"]["status"] == "done"
        assert turns == 3 and "Earlier attempts at this task failed" in [p for _, _, p in codex.prompts if "Task t2:" in p][0]


def test_reopen_after_default_branch_advances(tmp_path):
    github = RepoGitHub()
    client, pilot, codex = base_relay(tmp_path, github)
    with client:
        pid, project = create(client)
        finish(client, pid, project)
        old = project()["tasks"][0]
        github.commits.append(("external", "develop", ["app/src/main/MainActivity.kt"]))

        async def integrate(environment, session, model, prompt, remember):
            if "developer agent" not in prompt:
                return await FakeCodex.project_send(codex, environment, session, model, prompt, remember)
            assert "--- app/src/main/MainActivity.kt" in prompt
            return {"text": json.dumps({"summary": "Connect launcher", "edits": [
                {"path": "app/src/main/MainActivity.kt", "old": "X", "new": "Launcher"}]}),
                    "session": "22222222-2222-4222-8222-222222222223"}
        codex.project_send = integrate
        assert control(client, pid, action="reopen", task=old["id"]).status_code == 202
        wait_for(lambda: project()["status"] == "done" and len(project()["builds"]) == 3)
        fresh = project()["tasks"][0]
        assert fresh["base"] != old["base"] and fresh["pr"] != old["pr"]
        assert fresh["prior_attempts"][-1]["session"] == old["session"]
        assert fresh["merged_prs"] == [old["pr"]]
        assert project()["builds"][0]["verification"] == "ci_only"


def test_legacy_retry_refreshes_base_but_never_silently_accepts_changed_ci(tmp_path):
    import asyncio
    import pytest

    github = RepoGitHub()
    client, pilot, codex = base_relay(tmp_path, github)
    with client:
        pid, project = create(client)
        finish(client, pid, project)
    data = pilot.load(pid)
    task = data["tasks"][0]
    task.update(base="1"*40, sha=None, pr=None, branch=None, status="todo")
    data.update(status="running", workflow="b"*40)
    turns = len(codex.prompts)
    with pytest.raises(ValueError, match="workflow changed"):
        asyncio.run(pilot.work(data, task))
    asyncio.run(pilot.step_checking_repo(data))
    gate = data["approvals"][-1]
    assert gate["kind"] == "change_ci" and data["workflow"] == "b"*40
    pilot.apply_decision(data, {"approval": gate["id"], "decision": "approve"})
    asyncio.run(pilot.step_checking_repo(data))
    asyncio.run(pilot.work(data, task))
    assert data["status"] == "awaiting_approval" and data["approvals"][-1]["value"] == task["base"]
    assert "context_files" not in task and len(codex.prompts) == turns


def test_stopping_does_not_lose_the_interrupted_publication(tmp_path):
    from autopilot import Autopilot
    pilot = Autopilot(str(tmp_path / "relay.db"), None)
    pilot.initialize()
    project = {"id": "p", "status": "uncertain", "tasks": [], "frozen_from": "running",
               "flight": {"operation": "publish edits", "reply": "saved edits"}}
    pilot.apply_control(project, {"action": "stop"})
    pilot.save(project)
    project = pilot.load("p")
    pilot.apply_control(project, {"action": "resume"})
    assert project["status"] == "uncertain"
    pilot.apply_control(project, {"action": "retry"})
    assert project["reconcile"] and project["flight"]["reply"] == "saved edits"


def test_moved_base_preserves_pr_and_invalidates_old_merge_consent(tmp_path):
    import asyncio

    github = RepoGitHub()
    client, pilot, codex = base_relay(tmp_path, github)
    with client:
        pid, project = create(client)
        finish(client, pid, project)
    state = pilot.load(pid)
    task = state["tasks"][-1]
    state.update(status="running", autonomy="every_task")
    task["status"] = "merging"
    old = pilot.approval(state, "merge", "Old decision", task=task["id"], value=pilot.merge_key(task))
    old["status"] = "approved"
    before = (len(codex.prompts), len(github.prs), len(github.merged))
    github.commits.append(("external", "develop", []))
    asyncio.run(pilot.follow_ci(state, task))
    assert old["status"] == "expired" and task["status"] == "failed" and task["pr"]
    read = github.call

    async def closed(method, path, body=None):
        reply = await read(method, path, body)
        if "/pulls/" in path:
            reply.update(state="closed", merged=False)
        return reply

    github.call = closed
    pilot.recover_task(state, task["id"], "retry")
    asyncio.run(pilot.follow_ci(state, task))
    decision = state["approvals"][-1]
    assert decision["kind"] == "restart_task" and state["status"] == "awaiting_approval"
    pilot.apply_decision(state, {"approval": decision["id"], "decision": "approve"})
    assert task["base"] == decision["value"] and not task["pr"] and task["status"] == "todo"
    assert before == (len(codex.prompts), len(github.prs), len(github.merged))
