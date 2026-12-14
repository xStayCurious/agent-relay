import json

from fastapi.testclient import TestClient

from autopilot import Autopilot, extract_json
from dispatch_contract import NotSubmitted
from main import create_app
from test_main import AUTH, KEY, wait_for
from test_phase2 import OWNER, OWNER_AUTH

PLAN = {"repo_name": "Tip Calc", "summary": "Tip calculator", "platform": "Android", "stack": "Kotlin",
        "build": "android", "milestones": ["MVP"],
        "tasks": [{"title": "Scaffold", "objective": "Create app", "acceptance": "Builds", "milestone": 1},
                  {"title": "Split bill", "objective": "Add split", "acceptance": "Works", "milestone": 1}]}


class FakeCodex:
    def __init__(self):
        self.prompts, self.busy_once, self.ci_fixed = [], True, False

    async def send(self, environment, session, model, prompt, remember):
        assert len(prompt) <= 4000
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
        if "developer agent" in prompt:
            assert environment == "env-1"
            name = "Split" if "Split bill" in prompt else "Main"
            return {"text": json.dumps({"summary": f"Added {name}", "more": False,
                                        "files": [{"path": f"app/{name}.kt", "content": "class X"},
                                                  {"path": "../escape", "content": "no"}]}),
                    "session": f"2222222{len(self.prompts) % 10}-2222-4222-8222-222222222222"}
        if "CI build failed" in prompt:
            self.ci_fixed = True
            return {"text": json.dumps({"summary": "Fixed", "files": [{"path": "app/Main.kt", "content": "class Y"}]})}
        if "Decide what comes next" in prompt:
            return {"text": '{"add_tasks": [], "done": false, "note": "On track"}'}
        raise AssertionError(prompt)


class FakeGitHub:
    def __init__(self):
        self.repos, self.commits, self.prs, self.merged, self.runs_by_sha = [], [], {}, [], {}

    async def login(self):
        return "owner"

    async def create_repo(self, owner, name, private, description):
        self.repos.append((owner, name, private))
        return {}

    async def commit_files(self, repo, branch, base, message, files, delete=()):
        sha = f"{len(self.commits):040x}"
        self.commits.append((repo, branch, [f["path"] for f in files]))
        # first build of the scaffold fails once; everything else passes
        failing = branch.startswith("agent/t1") and not any(c[1] == branch for c in self.commits[:-1])
        self.runs_by_sha[sha] = [{"id": len(self.commits), "status": "completed", "event": "pull_request",
                                  "conclusion": "failure" if failing else "success", "html_url": "https://x"}]
        return sha

    async def call(self, method, path, body=None):
        if path.endswith("/issues"):
            return {"number": 7}
        if path.endswith("/pulls"):
            number = len(self.prs) + 1
            self.prs[number] = body
            return {"number": number}
        if "/merge" in path:
            self.merged.append(path)
            return {}
        return {}

    async def runs(self, repo, sha):
        return self.runs_by_sha.get(sha, [])

    async def artifacts(self, repo, run_id):
        return [{"id": 9, "name": "app-debug", "size_in_bytes": 10}]

    async def failure_notes(self, repo, sha):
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

        wait_for(lambda: project()["status"] == "needs_environment")
        assert github.repos == [("owner", "tip-calc", True)]
        assert client.post(f"/projects/{pid}/environment", headers=OWNER_AUTH, json={
            "reference": "https://chatgpt.com/codex/settings/environments/env-1"}).status_code == 202

        wait_for(lambda: project()["status"] == "done")
        final = project()
        assert [t["status"] for t in final["tasks"]] == ["done", "done"]
        assert codex.ci_fixed and len(github.merged) == 2
        assert final["builds"][0]["artifacts"][0]["url"].endswith("/artifacts/9")
        assert all("../escape" not in paths for _, _, paths in github.commits)
        assert final["iterations"] == 3  # two tasks plus one CI fix, within the limit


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

        wait_for(lambda: project()["status"] == "needs_environment")
        assert github.repos == []  # existing repository: no creation
        client.post(f"/projects/{pid}/environment", headers=OWNER_AUTH, json={"reference": "env-1"})
        wait_for(lambda: project()["status"] == "paused")
        assert "limit" in project()["reason"].lower()
        client.post(f"/projects/{pid}/control", headers=OWNER_AUTH, json={"action": "stop"})
        wait_for(lambda: project()["status"] == "stopped")
