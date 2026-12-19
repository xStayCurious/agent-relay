"""Acceptance case from Pegs and Jokers (commit ab980d0): the worker must be able to inspect the whole authorized
repository, and an implementation task must never be completed by a documentation-only change."""
from copy import deepcopy
import json
import runpy
import sqlite3

import pytest

from autopilot import Autopilot, repo_index
from test_autopilot import FakeCodex
from test_main import wait_for
from test_phase2 import OWNER_AUTH
from test_repo_onboarding import RepoGitHub
from test_resilience import relay as base_relay

PKG = "app/src/main/kotlin/com/xstaycurious/pegsandjokers"
MAIN = f"{PKG}/MainActivity.kt"
MATCH = f"{PKG}/game/engine/LocalMatch.kt"
STATUS = "docs/T17_INTEGRATION_STATUS.md"
PLAN = {"repo_name": "pegs", "summary": "Pegs and Jokers", "platform": "Android", "stack": "Kotlin", "build": "android",
        "milestones": ["Playable"], "tasks": [{"title": "Launcher shows BuildInfoScreen instead of the game",
                                               "objective": "Open the game from the launcher", "acceptance": "Game opens",
                                               "milestone": 1, "kind": "code"}]}


class PegsRepository(RepoGitHub):
    """The real repository's shape: long package paths, many game files and status documents."""
    def __init__(self):
        super().__init__()
        self.content = {MAIN: "class MainActivity {\n  fun onCreate() { setContent { BuildInfoScreen(info) } }\n}\n",
                        MATCH: "object LocalMatch {\n  fun startMatch(): Match = Match()\n}\n",
                        "app/build.gradle.kts": "plugins { id(\"com.android.application\") }\n",
                        "app/src/main/AndroidManifest.xml": "<manifest/>\n",
                        STATUS: "# T17\nThe game is not shown by the launcher.\n"}
        for i in range(60):  # enough paths that the old 2,500-character list cut MainActivity off
            self.content[f"{PKG}/game/feature{i:02d}/GameFeature{i:02d}Screen.kt"] = f"class GameFeature{i:02d}Screen\n"
        for name in ("LAUNCHER_GAME_NOTES", "GAME_SHOWS_PLAN", "BUILDINFOSCREEN_HISTORY"):
            self.content[f"docs/{name}.md"] = "# Notes about the launcher and the game\n"
        self.files = list(self.content) + self.files
        self.pr_files = {}

    async def snapshot(self, repo, sha):
        return {p: {"mode": "100644", "size": len(c), "path": p} for p, c in self.content.items()}

    async def source(self, repo, item):
        return self.content[item["path"]]

    async def commit_files(self, repo, branch, base, message, files, *, expected):
        sha = await super().commit_files(repo, branch, base, message, files, expected=expected)
        if branch.startswith("agent/"):
            self.pr_files[branch] = [f["path"] for f in files]
            self.content.update({f["path"]: f["content"] for f in files})
        return sha

    async def call(self, method, path, body=None):
        if method == "GET" and path.endswith("/files?per_page=100"):
            number = int(path.split("/pulls/")[1].split("/")[0])
            return [{"filename": p} for p in self.pr_files[self.prs[number]["head"]]]
        return await super().call(method, path, body)


class Worker(FakeCodex):
    """Scripted provider replies; `script` maps a predicate on the prompt to a reply."""
    def __init__(self, *script):
        super().__init__()
        self.busy_once, self.script = False, list(script)

    async def project_send(self, environment, session, model, prompt, remember):
        if "Propose the development plan" in prompt:
            self.prompts.append((environment, session, prompt))
            return {"text": json.dumps(PLAN)}
        for i, (when, reply) in enumerate(self.script):
            if when(prompt):
                self.prompts.append((environment, session, prompt))
                self.script.pop(i)
                return {"text": json.dumps(reply), "session": "33333333-3333-4333-8333-333333333333"}
        return await super().project_send(environment, session, model, prompt, remember)


FIX = {"status": "done", "summary": "Launcher opens the game",
       "edits": [{"path": MAIN, "old": "BuildInfoScreen(info)", "new": "GameScreen(LocalMatch.startMatch())"}]}


def relay(path, github, worker):
    client, pilot, _ = base_relay(path, github)
    pilot.codex = pilot.clients["codex"] = worker
    return client


def start(client):
    pid = client.post("/projects", headers=OWNER_AUTH, json={
        "idea": "Make the game playable", "mode": "feature", "repository": "owner/pegs", "planning": "immediate",
        "autonomy": "autonomous", "max_iterations": 6}).json()["id"]
    project = lambda: client.get(f"/projects/{pid}", headers=OWNER_AUTH).json()
    wait_for(lambda: project()["status"] in {"awaiting_approval", "done"})
    for a in project()["approvals"]:
        if a["status"] == "pending":
            client.post(f"/projects/{pid}/approvals/{a['id']}", headers=OWNER_AUTH, json={"decision": "approve"})
    return pid, project


def developer(worker):
    return [p for _, _, p in worker.prompts if "developer agent" in p or "repository round" in p]


def test_the_worker_inspects_the_whole_repository_and_integrates_the_game(tmp_path):
    github = PegsRepository()
    worker = Worker((lambda p: "developer agent" in p,
                     {"status": "need_context", "read": [MATCH, MAIN], "search": ["fun startMatch"],
                      "reason": "Need the engine entry point"}),
                    (lambda p: "repository round 1" in p, FIX))
    client = relay(tmp_path, github, worker)
    with client:
        pid, project = start(client)
        wait_for(lambda: project()["status"] == "done")
        final = project()
        first, second = developer(worker)
        assert MAIN.rsplit("/", 1)[1] in first and "Repository index" in first  # the full index, nothing cut off
        assert f"--- {MATCH}\nobject LocalMatch" in second and f"{MATCH}:2: fun startMatch()" in second
        t1 = final["tasks"][0]
        assert t1["status"] == "done" and t1["changed"] == [MAIN] and t1["context_rounds"] == 1
        assert final["iterations"] == 1  # a context round is not an attempt
        assert "GameScreen(LocalMatch.startMatch())" in github.content[MAIN]
        assert [github.pr_files[pr["head"]] for pr in github.prs.values()] == [[MAIN]]


def test_documentation_only_delivery_is_refused_and_corrected_before_any_commit(tmp_path):
    github = PegsRepository()
    docs = {"status": "done", "summary": "Status report", "files": [{"path": "docs/T17_STATUS_2.md", "content": "# Blocked\n"}]}
    worker = Worker((lambda p: "developer agent" in p, docs),
                    (lambda p: "documentation only" in p and "repository round 1" in p, FIX))
    client = relay(tmp_path, github, worker)
    with client:
        pid, project = start(client)
        wait_for(lambda: project()["status"] == "done")
        assert [github.pr_files[pr["head"]] for pr in github.prs.values()] == [[MAIN]]  # no docs-only PR
        assert project()["iterations"] == 1


def test_a_blocked_worker_triggers_one_replan_instead_of_repeated_attempts(tmp_path):
    github = PegsRepository()
    split = {"diagnosis": "Wire navigation first.", "tasks": [
        {"title": "Add the game screen", "objective": "GameScreen composable", "acceptance": "Builds", "kind": "code",
         "files": [MATCH]},
        {"title": "Open it from MainActivity", "objective": "Call GameScreen", "acceptance": "Game opens", "kind": "code",
         "files": [MAIN]}]}
    worker = Worker((lambda p: "Task t1:" in p and "developer agent" in p,
                     {"status": "blocked", "reason": "Needs a navigation design decision", "missing": ["navigation library"]}),
                    (lambda p: "could not be completed" in p, split),
                    (lambda p: "Task t2:" in p, {"status": "done", "summary": "Screen", "files": [
                        {"path": f"{PKG}/game/GameScreen.kt", "content": "fun GameScreen(m: Match) {}\n"}]}),
                    (lambda p: "Task t3:" in p, FIX))
    client = relay(tmp_path, github, worker)
    with client:
        pid, project = start(client)
        wait_for(lambda: project()["status"] == "done")
        tasks = {t["id"]: t for t in project()["tasks"]}
        assert tasks["t1"]["status"] == "superseded" and tasks["t1"]["attempts"] == 1
        assert tasks["t1"]["history"][-1]["kind"] == "blocked" and "navigation design" in tasks["t1"]["history"][-1]["reason"]
        assert "Repository index" in next(p for _, _, p in worker.prompts if "could not be completed" in p)
        t3 = next(p for _, _, p in worker.prompts if "Task t3:" in p)
        assert f"--- {MAIN}\n" in t3  # the manager named the file and the worker was shown it first
        assert tasks["t2"]["status"] == tasks["t3"]["status"] == "done"


def test_docs_only_completions_from_the_earlier_relay_are_found_and_reopened(tmp_path):
    github = PegsRepository()
    worker = Worker((lambda p: "developer agent" in p, FIX))
    client = relay(tmp_path, github, worker)
    with client:
        pid, project = start(client)
        wait_for(lambda: project()["status"] == "done")
    # What the earlier relay left: t1 merged a status document and counted as done.
    github.pr_files[github.prs[1]["head"]] = [STATUS]
    github.content[MAIN] = github.content[MAIN].replace("GameScreen(LocalMatch.startMatch())", "BuildInfoScreen(info)")
    with sqlite3.connect(tmp_path / "relay.db") as db:
        data = json.loads(db.execute("SELECT data FROM autopilot_projects WHERE id=?", (pid,)).fetchone()[0])
        for key in ("changed", "audited"):
            data["tasks"][0].pop(key, None), data.pop(key, None)
        db.execute("UPDATE autopilot_projects SET data=? WHERE id=?", (json.dumps(data), pid))
    worker = Worker((lambda p: "developer agent" in p and "documentation only" in p, FIX))
    client = relay(tmp_path, github, worker)
    with client:
        wait_for(lambda: project()["tasks"][0].get("docs_only"))
        assert project()["status"] == "done" and worker.prompts == []  # found read-only; nothing ran
        assert client.post(f"/projects/{pid}/control", headers=OWNER_AUTH,
                           json={"action": "reopen", "task": "t1"}).status_code == 202
        wait_for(lambda: project()["status"] == "done" and project()["tasks"][0]["status"] == "done"
                 and project()["tasks"][0].get("merged_prs"))
        t1 = project()["tasks"][0]
        assert t1["merged_prs"] == [1] and t1["pr"] == 2 and t1["changed"] == [MAIN]
        assert "GameScreen(LocalMatch.startMatch())" in github.content[MAIN]


def test_the_index_lists_every_path_compactly():
    paths = [f"{PKG}/game/feature{i:02d}/S{i}.kt" for i in range(60)] + [MAIN]
    text, collapsed = repo_index(paths, 9000)
    assert "MainActivity.kt" in text and not collapsed and len(text) < len(", ".join(paths))
    small, collapsed = repo_index(paths, 600)
    assert len(small) < 900 and collapsed and "ask to list" in small


def test_pinned_example_and_large_file_edit_are_scoped(tmp_path):
    import asyncio
    import pytest
    from autopilot import Autopilot, DEFAULT_CONTEXT

    class Draft(PegsRepository):
        async def call(self, method, path, body=None):
            assert path.endswith("/pulls/3")
            return {"base": {"repo": self.info}, "head": {"repo": self.info, "sha": "b"*40}}

    github = Draft()
    pilot = Autopilot(str(tmp_path / "relay.db"), None, github)
    pilot.initialize()
    project = {"id": "eg", "repository": "owner/pegs", "repo_id": github.info["id"]}
    task = {"id": "t1", "guidance": ["Use PR #3@bbbbbbbb"], "context_files": []}
    request = {"example_pr": 3, "read": [MAIN]}
    reply = asyncio.run(pilot.example_context(project, task, request, DEFAULT_CONTEXT))
    assert "BuildInfoScreen" in reply and not task["context_files"]
    project["repo_id"] += 1
    assert "BuildInfoScreen" not in asyncio.run(pilot.example_context(project, task, request, DEFAULT_CONTEXT))
    github.content[MAIN] = "unseen\r\n" + "padding\r\n"*4000 + "visible\r\n"
    repo = project["repository"]
    tree = asyncio.run(github.snapshot(repo, "a"*40))
    reply = asyncio.run(pilot.context_reply(repo, task, {"read": [MAIN], "line": 4002}, tree, [MAIN], DEFAULT_CONTEXT))
    assert "visible" in reply and "unseen" not in reply

    def edit(old):
        return asyncio.run(pilot.changes({"edits": [{"path": MAIN, "old": old, "new": "wired"}]},
                                         tree, [], repo, task["excerpts"]))
    assert edit("visible")[MAIN].endswith("wired\r\n")
    with pytest.raises(ValueError, match="outside"):
        edit("unseen")


class LauncherRepository(PegsRepository):
    async def artifacts(self, repo, run_id):
        return [{"id": 51, "name": "launcher", "size_in_bytes": 10, "expired": False,
                 "workflow_run": {"id": run_id, "head_sha": f"{run_id - 1:040x}",
                                  "repository_id": self.info["id"]}}]


@pytest.mark.parametrize("wired", [False, True])
def test_green_build_and_launcher_behavior_are_separate(tmp_path, wired):
    # A runnable, offline launcher surrogate in the existing fake repository.
    # FakeGitHub supplies CI metadata; the test compiles and runs the delivered source.
    github = LauncherRepository()
    launcher = "app/launcher.py"
    github.content[launcher] = (
        "def launch():\n"
        "    return {'screen': 'build info'}\n\n"
        "def play():\n"
        "    return {'screen': 'game', 'move': lambda turn: turn + 1}\n"
    )
    worker = Worker((lambda p: "developer agent" in p, {"status": "need_context", "read": [launcher]}),
                    (lambda p: "repository round 1" in p, {
        "status": "done", "summary": "Update launcher",
        "edits": [{"path": launcher, "old": "return {'screen': 'build info'}",
                   "new": "return play()" if wired else "return {'screen': 'version info'}"}],
    }))
    with relay(tmp_path, github, worker) as client:
        pid, project = start(client)
        wait_for(lambda: project()["status"] == "done")
        snapshot = project()
        build, task = snapshot["builds"][0], snapshot["tasks"][0]
        assert github.pr_files[task["branch"]] == [launcher]
        assert build["verification"] == "ci_only"
        assert build["artifacts"] and "functional_evidence" not in build

        delivered = tmp_path / "launcher.py"
        delivered.write_text(github.content[launcher])
        compile(delivered.read_text(), str(delivered), "exec")
        screen = runpy.run_path(str(delivered))["launch"]()
        behavior_passed = screen["screen"] == "game" and screen["move"](1) == 2
        assert behavior_passed is wired

        url = f"/projects/{pid}/acceptance"
        key = {field: build[field] for field in ("run", "attempt", "sha")}
        for mismatch in ({"attempt": key["attempt"] + 1}, {"run": key["run"] + 100}, {"sha": "f" * 40}):
            assert client.post(url, headers=OWNER_AUTH, json=key | mismatch).status_code == 409
        for field, value in (("run_attempt", 99), ("sha", "f" * 40), ("id", "t999"),
                             ("objective", "New objective"), ("acceptance", "New criteria"),
                             ("guidance", ["New guidance"]), ("artifacts", [777])):
            stale = deepcopy(snapshot)
            stale["tasks"][0][field] = value
            assert Autopilot.match_build(stale, key) is None
        different_repo = snapshot | {"repo_id": snapshot["repo_id"] + 1}
        assert Autopilot.match_build(different_repo, key) is None
        if not behavior_passed:
            assert "owner_accepted_at" not in project()["builds"][0]
            return

        assert client.post(url, headers=OWNER_AUTH, json=key).status_code == 202
        wait_for(lambda: project()["builds"][0].get("functional_evidence"))
        verified = project()["builds"][0]
        assert verified["verification"] == "ci_only"
        assert verified["functional_evidence"] == key | {
            "source": "owner_attestation", "at": verified["owner_accepted_at"],
            "scope": {"repository": snapshot["repository"], "repo_id": snapshot["repo_id"],
                      "objective": task["objective"], "criteria": task["acceptance"], "guidance": []},
            "task": task["id"], "artifact_ids": task["artifacts"],
        }
