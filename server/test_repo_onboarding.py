import base64
import io
import json
from urllib.error import HTTPError

from fastapi.testclient import TestClient

from autopilot import Autopilot, GitHub, GitHubError, WORKFLOW
from main import create_app
from repo_check import AGENTRELAY_WORKFLOW, detect_build, triggers
from test_autopilot import FakeCodex, FakeGitHub
from test_main import KEY, wait_for
from test_phase2 import OWNER, OWNER_AUTH

CI = ".github/workflows/ci.yml"
PR_ONLY = "name: CI\non:\n  pull_request:\n    branches: [develop]\n  push:\n    branches: [develop]\njobs: {}\n"
RELEASE_ONLY = "name: Release\non:\n  push:\n    tags: ['v*']\njobs: {}\n"


class RepoGitHub(FakeGitHub):
    """An existing private repository the relay did not create: default branch develop, its own workflows."""
    info = {"id": 21, "full_name": "owner/pegs", "default_branch": "develop", "private": True, "archived": False,
            "permissions": {"admin": True, "push": True, "pull": True}}

    def __init__(self, visible=True, workflows=None, protected=False):
        super().__init__()
        self.visible, self.protected = visible, protected
        self.workflows = {CI: PR_ONLY} if workflows is None else workflows
        self.files = ["settings.gradle.kts", "app/build.gradle.kts", "app/src/main/AndroidManifest.xml", "gradlew", "README.md"]
        self.calls, self.ci_path = [], CI

    async def commit_files(self, repo, branch, base, message, files, *, expected):
        if self.protected and branch == base:
            raise GitHubError(422, f"GitHub 422 on POST /repos/{repo}/git/refs: protected branch", "POST")
        if branch == base:  # an owner-approved workflow on the default branch
            for f in files:
                self.workflows[f["path"]] = f["content"]
            self.ci_path = files[0]["path"]
            self.commits.append((repo, branch, [f["path"] for f in files]))
            return f"{len(self.commits):040x}"
        sha = await super().commit_files(repo, branch, base, message, files, expected=expected)
        run = self.runs_by_sha[sha][0]
        run.update(path=self.ci_path, event="pull_request" if self.ci_path == CI else "push",
                   head_repository=self.info, conclusion="success")
        return sha

    async def call(self, method, path, body=None):
        self.calls.append((method, path))
        if path == "/repos/owner/pegs":
            if not self.visible:
                raise GitHubError(404, "GitHub 404 on GET /repos/owner/pegs: Not Found", "GET /repos/owner/pegs")
            return dict(self.info)
        if "/git/trees/" in path:
            return {"tree": [{"path": p, "type": "blob", "mode": "100644", "size": 7} for p in self.files], "truncated": False}
        if "/actions/workflows" in path:
            return {"workflows": [{"path": p, "name": p, "state": "active"} for p in self.workflows]}
        if "/contents/" in path:
            name = path.split("/contents/")[1].split("?")[0]
            if name not in self.workflows:
                raise GitHubError(404, f"GitHub 404 on GET contents/{name}: Not Found", "GET")
            return {"type": "file", "sha": "a" * 40, "content": base64.b64encode(self.workflows[name].encode()).decode()}
        if method == "GET" and "/pulls/" in path:
            pr = await super().call(method, path, body)
            pr["base"] = {"repo": self.info, "ref": "develop", "sha": await self.head("x", "develop")}
            pr["head"]["repo"] = self.info
            return pr
        return await super().call(method, path, body)

    async def artifacts(self, repo, run_id):
        return []  # the owner's workflow uploads nothing; not required for an adopted workflow


def relay(tmp_path, github):
    path = str(tmp_path / "relay.db")
    codex = FakeCodex()
    codex.busy_once = False
    pilot = Autopilot(path, codex, github, poll=0.01, backoff=0)
    return TestClient(create_app(path, KEY, owner_key=OWNER, autopilot=pilot)), pilot, codex


def create(client, **extra):
    pid = client.post("/projects", headers=OWNER_AUTH, json={
        "idea": "Add a scoreboard", "mode": "feature", "repository": "owner/pegs", "planning": "immediate",
        "autonomy": "autonomous", "max_iterations": 6} | extra).json()["id"]
    return pid, lambda: client.get(f"/projects/{pid}", headers=OWNER_AUTH).json()


def finish(client, pid, project):
    """Approve the plan (the use_repo gate) and run to the end."""
    wait_for(lambda: project()["status"] in {"awaiting_approval", "done"})
    for a in project()["approvals"]:
        if a["status"] == "pending":
            assert a["kind"] == "use_repo"
            client.post(f"/projects/{pid}/approvals/{a['id']}", headers=OWNER_AUTH, json={"decision": "approve"})
    wait_for(lambda: project()["status"] == "done")


def test_inaccessible_repository_blocks_before_planning_and_recovers_with_recheck(tmp_path):
    github = RepoGitHub(visible=False)
    client, _, codex = relay(tmp_path, github)
    with client:
        pid, project = create(client)
        wait_for(lambda: project()["status"] == "blocked")
        reason, check = project()["reason"], project()["repo_check"]
        assert "GET /repos/owner/pegs" in reason and "Repository access" in reason
        assert check["problems"][0]["code"] == "repo_inaccessible" and codex.prompts == []  # no AI turn spent
        github.visible = True  # the owner grants the token access
        client.post(f"/projects/{pid}/control", headers=OWNER_AUTH, json={"action": "recheck"})
        finish(client, pid, project)
        final = project()
        assert final["base_branch"] == "develop" and final["ci"] == {"path": CI, "source": "existing", "artifact": None}
        assert final["plan"]["build"] == "android"  # from the repository's files, not the manager's guess
        assert all(t["status"] == "done" for t in final["tasks"]) and len(github.merged) == 2
        assert all(pr["base"] == "develop" for pr in github.prs.values())
        assert "Existing repository: default branch develop" in next(p for _, _, p in codex.prompts if "Propose" in p)


def test_missing_workflow_is_added_only_with_owner_approval(tmp_path):
    github = RepoGitHub(workflows={".github/workflows/release.yml": RELEASE_ONLY})
    client, _, codex = relay(tmp_path, github)
    with client:
        pid, project = create(client)
        wait_for(lambda: project()["status"] == "awaiting_approval")
        check = project()["repo_check"]
        assert check["workflows"][0]["eligible"] is False and "does not run" in check["workflows"][0]["reason"]
        assert "assembleDebug" in check["suggested_workflow"]["content"] and codex.prompts == []
        approval = project()["approvals"][0]
        assert approval["kind"] == "add_workflow" and AGENTRELAY_WORKFLOW in approval["text"]
        assert not any(c[1] == "develop" for c in github.commits)  # nothing written before approval
        client.post(f"/projects/{pid}/approvals/{approval['id']}", headers=OWNER_AUTH, json={"decision": "approve"})
        wait_for(lambda: project()["approvals"][-1]["kind"] == "use_repo")
        finish(client, pid, project)
        assert project()["ci"]["path"] == AGENTRELAY_WORKFLOW
        assert ("owner/pegs", "develop", [AGENTRELAY_WORKFLOW]) in github.commits


def test_protected_branch_gets_a_pull_request_for_the_workflow(tmp_path):
    github = RepoGitHub(workflows={}, protected=True)
    client, *_ = relay(tmp_path, github)
    with client:
        pid, project = create(client)
        wait_for(lambda: project()["status"] == "awaiting_approval")
        approval = project()["approvals"][0]
        client.post(f"/projects/{pid}/approvals/{approval['id']}", headers=OWNER_AUTH, json={"decision": "approve"})
        wait_for(lambda: project()["status"] == "blocked")
        assert "Opened PR #1" in project()["reason"] and "protected branch" in project()["reason"]
        assert github.prs[1]["base"] == "develop" and github.prs[1]["head"].startswith("agentrelay/setup-ci-")


def test_stored_project_resumes_through_the_check_keeping_tasks_session_and_usage(tmp_path):
    github = RepoGitHub()
    client, pilot, _ = relay(tmp_path, github)
    with client:
        pid, project = create(client)
        wait_for(lambda: project()["status"] == "awaiting_approval")
        # The shape of a project the old relay blocked on its build.yml assumption: plan approved, no repository
        # check or CI record, a manager session and recorded usage.
        stored = pilot.load(pid)
        for key in ("ci", "workflow", "repo_check", "base_branch"):
            stored.pop(key, None)
        stored["approvals"][0]["status"] = "approved"
        stored["usage"] = dict(stored.get("usage") or {}, input_tokens=3500)
        stored.update(status="blocked", reason="Check project settings and GitHub. GitHub 404: Not Found",
                      manager_session="claude-session-1")
        pilot.save(stored)
        client.post(f"/projects/{pid}/control", headers=OWNER_AUTH, json={"action": "resume"})
        wait_for(lambda: project()["status"] == "done")
        final = project()
        assert final["manager_session"] == "claude-session-1" and final["usage"]["input_tokens"] >= 3500
        assert [t["id"] for t in final["tasks"]] == ["t1", "t2"] and final["ci"]["path"] == CI
        assert [e["kind"] for e in final["events"]].count("repo") >= 2  # checked at creation and again on resume


def test_repository_preview_and_errors_name_the_operation(tmp_path):
    github = RepoGitHub(visible=False)
    client, *_ = relay(tmp_path, github)
    with client:
        report = client.get("/projects/github/repository?name=owner/pegs", headers=OWNER_AUTH).json()
        assert report["ok"] is False and report["problems"][0]["operation"] == "GET /repos/owner/pegs"
        github.visible = True
        report = client.get("/projects/github/repository?name=https://github.com/owner/pegs", headers=OWNER_AUTH).json()
        assert report["ok"] and report["default_branch"] == "develop" and report["workflow"] == CI
        assert report["build"] == "android" and "app/" in report["top"]

    real = GitHub("token")

    class Opener:
        def open(self, request, timeout):
            raise HTTPError(request.full_url, 403, "Forbidden", {"X-Accepted-GitHub-Permissions": "contents=write"},
                            io.BytesIO(json.dumps({"message": "Resource not accessible by personal access token"}).encode()))

    real.opener = Opener()
    try:
        real._call("POST", "/repos/owner/pegs/git/refs?x=1", {})
    except GitHubError as exc:
        assert str(exc) == ("GitHub 403 on POST /repos/owner/pegs/git/refs: Resource not accessible by personal "
                            "access token (the token needs: contents=write)")


def test_triggers_and_build_detection():
    on = triggers("on:\n  push:\n    branches: ['**', '!agent/**']\n  workflow_dispatch:\n", "main")
    assert on["push"] is False and on["pull_request"] is False
    assert triggers("on: [push]", "main")["push"] is True
    assert triggers("on:\n  pull_request:\n    branches: [main]\n", "develop")["pull_request"] is False
    assert triggers("on:\n  push:\n    paths: ['src/**']\n", "main")["paths_filtered"] is True
    assert detect_build(["package.json", "src/a.ts"])[0] == "node"
    assert detect_build(["pyproject.toml"])[0] == "python"
    assert detect_build(["main.go", "go.mod"]) == ("generic", ["go.mod"])


def test_preview_shows_what_the_default_model_resolves_to(tmp_path):
    from test_provider_models import CatalogClaude, CatalogCodex
    path = str(tmp_path / "relay.db")
    pilot = Autopilot(path, CatalogCodex(), RepoGitHub(), claude=CatalogClaude(), poll=0.01, backoff=0)
    with TestClient(create_app(path, KEY, owner_key=OWNER, autopilot=pilot)) as client:
        agents = client.post("/projects/preview/agents", headers=OWNER_AUTH,
                             json={"agents": {"manager": {"provider": "claude"},
                                              "worker": {"provider": "claude", "model": "haiku"}}}).json()["agents"]
        assert agents["manager"]["model"] is None and agents["manager"]["expected_model"] == "claude-sonnet-9"
        assert agents["worker"]["expected_model"] == "claude-haiku-9"
        assert agents["reviewer"]["provider"] == "codex" and agents["reviewer"]["expected_model"] == "gpt-small"
