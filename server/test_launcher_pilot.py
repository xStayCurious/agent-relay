"""Offline comparison of the two Projects delivery paths against one Android fixture."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from autopilot import Autopilot, GitHubError, WORKFLOW, connect
from dispatch_contract import SubmissionUncertain
from main import create_app
from test_main import AUTH, KEY, wait_for
from test_phase2 import OWNER, OWNER_AUTH
from test_repository_context import PegsRepository, Worker

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/launcher-pilot"
LAUNCHER = "app/src/main/java/org/agentrelay/pilot/Launcher.java"
ACTIVITY = "app/src/main/java/org/agentrelay/pilot/MainActivity.java"
BEFORE, AFTER = "showBuildInfo.run();", "showGame.run();"
_, OBJECTIVE, CRITERIA = (FIXTURE / "TASK.md").read_text().strip().split("\n\n")
MODEL = "gpt-6.2-sol"
BUDGETS = {"max_turns": 10, "max_turn_hours": 0.5, "providers": {"codex": {"max_turns": 10}}}
ENVIRONMENT = "synthetic-environment"
SESSION = "33333333-3333-4333-8333-333333333333"


class PilotGitHub(PegsRepository):
    def __init__(self):
        super().__init__()
        paths = [".gitignore", WORKFLOW, "README.md", "TASK.md", "settings.gradle.kts",
                 "app/build.gradle.kts", "app/src/main/AndroidManifest.xml",
                 "acceptance/check.sh", "acceptance/LauncherAcceptance.java"]
        paths += [str(p.relative_to(FIXTURE)) for p in (FIXTURE / "app/src/main/java").rglob("*.java")]
        self.content = {path: (FIXTURE / path).read_text() for path in sorted(paths)}
        self.files = list(self.content)
        self.workflows = {WORKFLOW: self.content[WORKFLOW]}
        self.ci_path = WORKFLOW
        self.writes = []
        self.lose_pr_response = True
        self.pr_lost = False

    async def commit_files(self, repo, branch, base, message, files, *, expected):
        self.writes.append("relay")
        return await super().commit_files(repo, branch, base, message, files, expected=expected)

    async def native_write(self, prompt):
        base = re.search(r"Commit exactly once on top of ([a-f0-9]{40})", prompt)[1]
        marker = re.search(r"standalone commit message line: (AgentRelay-[a-f0-9]+)", prompt)[1]
        branch = re.search(r"Push only refs/heads/(agent/[^ ]+)", prompt)[1]
        self.writes.append("simulated-native")
        return await super().commit_files(
            self.info["full_name"], branch, "develop", f"Wire launcher\n\n{marker}",
            [{"path": LAUNCHER, "content": self.content[LAUNCHER].replace(BEFORE, AFTER)}], expected=base)

    async def call(self, method, path, body=None):
        if method == "GET" and "/compare/" in path:
            return {"files": [{"filename": LAUNCHER, "status": "modified"}]}
        if method == "GET" and "/commits/" in path:
            return {"parents": [{"sha": self.expected}], "commit": {"message": self.message},
                    "files": [{"filename": LAUNCHER, "status": "modified"}]}
        if method == "GET" and "/pulls?" in path and "state=open" in path:
            return [await super().call("GET", f"/repos/{self.info['full_name']}/pulls/{number}") | {"number": number}
                    for number in self.prs]
        if method == "POST" and path.endswith("/pulls") and self.lose_pr_response:
            self.lose_pr_response = False
            await super().call(method, path, body)
            self.pr_lost = True
            raise GitHubError(0, "Synthetic lost PR response", "POST", "connection", retry_after=0.01)
        return await super().call(method, path, body)

    async def runs(self, repo, sha):
        runs = await super().runs(repo, sha)
        return runs + [r | {"id": r["id"] + 1000, "head_branch": "other-branch"} for r in runs]

    async def artifacts(self, repo, run_id):
        run = next(r for runs in self.runs_by_sha.values() for r in runs if r["id"] == run_id)
        origin = {"id": run_id, "head_sha": run["head_sha"], "repository_id": self.info["id"]}
        valid = {"id": 51, "name": "app-debug", "size_in_bytes": 10, "expired": False, "workflow_run": origin}
        return [valid | {"id": 52, "workflow_run": origin | {"repository_id": 999}}, valid]


class PilotWorker(Worker):
    def __init__(self, github, *, interrupt=False):
        super().__init__()
        self.github, self.interrupt = github, interrupt
        self.dispatched = []
        self.plan = {"repo_name": "pilot", "summary": "Launcher fixture", "platform": "Android",
                     "stack": "Java", "build": "android", "milestones": ["Launcher"],
                     "tasks": [{"title": "Connect Android launcher", "objective": OBJECTIVE,
                                "acceptance": CRITERIA, "kind": "code", "milestone": 1}]}

    async def project_send(self, environment, session, model, prompt, remember):
        if "Propose the development plan" in prompt:
            return {"text": json.dumps(self.plan)}
        self.dispatched.append((environment, session, model, prompt))
        remember(SESSION)
        if self.interrupt:
            raise SubmissionUncertain("Synthetic lost provider response")
        if environment == ENVIRONMENT:
            reply = {"sha": await self.github.native_write(prompt), "summary": "Wired existing game"}
        elif session is None:
            reply = {"status": "need_context", "read": [ACTIVITY, LAUNCHER]}
        else:
            assert any(self.github.content[LAUNCHER].strip() in sent for _, _, _, sent in self.dispatched)
            reply = {"status": "done", "summary": "Wired existing game",
                     "edits": [{"path": LAUNCHER, "old": BEFORE, "new": AFTER}]}
        return {"text": json.dumps(reply), "session": SESSION, "usage_kind": "per_turn",
                "usage": {"input_tokens": 100, "output_tokens": 10, "cached_input_tokens": 5}}


def start(client, delivery):
    request = {"idea": OBJECTIVE, "mode": "feature", "repository": "owner/pegs", "planning": "immediate",
               "delivery": delivery, "model": MODEL, "autonomy": "every_task", "max_iterations": 1,
               "max_hours": 1, "max_agent_minutes": 30, "config": {"budgets": BUDGETS}}
    response = client.post("/projects", headers=OWNER_AUTH, json=request)
    assert response.status_code == 201, response.text
    url = f"/projects/{response.json()['id']}"

    def project():
        return client.get(url, headers=OWNER_AUTH).json()

    wait_for(lambda: project()["status"] == "awaiting_approval")
    approval = next(a for a in project()["approvals"] if a["status"] == "pending")
    assert approval["kind"] == "use_repo"
    assert client.post(f"{url}/approvals/{approval['id']}", headers=AUTH, json={"decision": "approve"}).status_code == 403
    assert client.post(f"{url}/approvals/{approval['id']}", headers=OWNER_AUTH, json={"decision": "approve"}).status_code == 202
    if delivery == "push":
        wait_for(lambda: project()["status"] == "needs_environment")
        assert client.post(f"{url}/environment", headers=OWNER_AUTH,
                           json={"reference": ENVIRONMENT}).status_code == 202
    def start_approval():
        return next((a for a in project()["approvals"]
                     if a["kind"] == "start_task" and a["status"] == "pending"), None)

    wait_for(start_approval)
    assert client.post(f"{url}/approvals/{start_approval()['id']}", headers=OWNER_AUTH,
                       json={"decision": "approve"}).status_code == 202
    return url, project


@pytest.mark.parametrize("delivery, turn_count", [("relay", 2), ("push", 1)])
def test_rehearse_launcher_delivery(tmp_path, delivery, turn_count):
    github = PilotGitHub()
    worker = PilotWorker(github)
    pilot = Autopilot(str(tmp_path / "relay.db"), worker, github, poll=0.01, backoff=0)
    started = time.monotonic()
    with TestClient(create_app(pilot.path, KEY, owner_key=OWNER, autopilot=pilot)) as client:
        url, project = start(client, delivery)
        wait_for(lambda: project()["status"] == "awaiting_approval" and project()["builds"])
        state = project()
        task, build = state["tasks"][0], state["builds"][0]
        assert task["status"] == "review" and not github.merged
        assert (task["objective"], task["acceptance"]) == (OBJECTIVE, CRITERIA)
        assert state["max_iterations"] == 1 and state["max_hours"] == 1 and state["max_agent_minutes"] == 30
        assert state["effective"]["budgets"]["max_turns"] == 10
        assert github.writes == ["relay" if delivery == "relay" else "simulated-native"]
        assert github.pr_lost and len(github.prs) == 1
        assert any("reconciled the interrupted publication" in e["text"] for e in state["events"])
        assert task["branch"].startswith("agent/t1-")
        assert task["previous"] == "f" * 40
        assert task["sha"] == build["sha"] and task["run"] == build["run"]
        assert build["verification"] == "ci_only" and [a["id"] for a in build["artifacts"]] == [51]
        assert "functional_evidence" not in build
        assert len(worker.dispatched) == turn_count
        environment, session, model, prompt = worker.dispatched[0]
        assert session is None and model == MODEL
        assert environment == (ENVIRONMENT if delivery == "push" else None)
        assert all(value in prompt for value in (OBJECTIVE, CRITERIA, task["previous"]))
        if delivery == "relay":
            assert task["context_rounds"] == 1 and task["requested_files"] == [ACTIVITY, LAUNCHER]
        with connect(pilot.path) as db:
            rows = [json.loads(data) for (data,) in db.execute("SELECT data FROM autopilot_turns ORDER BY rowid")]
        records = [r for r in rows if r["role"] == "worker"]
        assert [r["prompt_bytes"] for r in records] == [len(p.encode()) for _, _, _, p in worker.dispatched]
        assert all((r["repository_context_bytes"] > 0 if delivery == "relay" else
                    r["repository_context_bytes"] is None) for r in records)
        assert all(r["usage"]["cached_input_tokens"] == 5 for r in records)
        assert ACTIVITY in github.content and AFTER in github.content[LAUNCHER]

        if not shutil.which("javac"):
            if os.environ.get("AGENTRELAY_REQUIRE_JDK"):
                pytest.fail("Launcher pilot CI requires javac")
            return  # Protocol still exercised. CI requires the JVM oracle.
        checkout = tmp_path / "candidate"
        shutil.copytree(FIXTURE, checkout)
        baseline = subprocess.run(["bash", checkout / "acceptance/check.sh"], capture_output=True, text=True)
        assert baseline.returncode != 0 and "opened build information" in baseline.stderr
        (checkout / LAUNCHER).write_text(github.content[LAUNCHER])
        subprocess.run(["bash", checkout / "acceptance/check.sh"], check=True)
        receipt = {k: build[k] for k in ("run", "attempt", "sha")}
        assert client.post(f"{url}/acceptance", headers=OWNER_AUTH, json=receipt).status_code == 202
        wait_for(lambda: project()["builds"][0].get("functional_evidence"))
        assert project()["builds"][0]["functional_evidence"]["source"] == "owner_attestation"
        assert client.post(f"{url}/control", headers=OWNER_AUTH, json={"action": "pause"}).status_code == 202
        wait_for(lambda: project()["status"] == "paused")
        print(json.dumps({"delivery": delivery, "elapsed_local_seconds": round(time.monotonic() - started, 2),
                          "worker_turns": turn_count, "relay_context_rounds": task.get("context_rounds", 0),
                          "relay_requested_paths": len(task.get("requested_files", [])),
                          "relay_context_bytes": [r["repository_context_bytes"] for r in records],
                          "worker_prompt_bytes": [r["prompt_bytes"] for r in records],
                          "simulated_ci_runs": 1, "local_interaction": "passed"}))


def test_interrupted_native_turn_requires_owner_resolution(tmp_path):
    github = PilotGitHub()
    worker = PilotWorker(github, interrupt=True)
    pilot = Autopilot(str(tmp_path / "relay.db"), worker, github, poll=0.01, backoff=0)
    with TestClient(create_app(pilot.path, KEY, owner_key=OWNER, autopilot=pilot)) as client:
        url, project = start(client, "push")
        wait_for(lambda: project()["status"] == "uncertain")
        assert project()["flight"]["thread"] == SESSION
        assert client.post(f"{url}/control", headers=OWNER_AUTH, json={"action": "resume"}).status_code == 409
        assert client.post(f"{url}/control", headers=OWNER_AUTH, json={"action": "stop"}).status_code == 202
        wait_for(lambda: project()["status"] == "stopped")
        assert len(worker.dispatched) == 1 and github.writes == [] and github.prs == {}
