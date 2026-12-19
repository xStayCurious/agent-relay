"""Regression (0.9.3, Pegs and Jokers): "Expected a small regular source file" stopped whole steps. One rule now
decides which files agents can see and edit; executable text files work and keep their mode; oversized, binary,
symlinked or undecodable files are skipped and reported by path."""
import asyncio
import base64
import hashlib
import json
import sqlite3

import pytest

from autopilot import GitHub, MAX_SOURCE_BYTES, SourceUnavailable, unavailable
from test_main import wait_for
from test_phase2 import OWNER_AUTH
from test_repository_context import FIX, MAIN, MATCH, PegsRepository, Worker, developer, relay, start

GRADLEW, BIG, LATIN1, LINK = "gradlew", "app/src/main/assets/rules_dump.json", "app/legacy.txt", "app/current"


def sha(path):
    return hashlib.sha1(path.encode()).hexdigest()


class Blobs(GitHub):
    """The real GitHub.source over canned blobs."""
    def __init__(self, blobs):
        super().__init__("token")
        self.blobs_by_sha = {sha(p): c for p, c in blobs.items()}

    async def call(self, method, path, body=None):
        content = self.blobs_by_sha[path.rsplit("/", 1)[1]]
        return {"content": base64.b64encode(content if isinstance(content, bytes) else content.encode()).decode()}


def item(path, mode="100644", size=10):
    return {"path": path, "mode": mode, "size": size, "sha": sha(path), "type": "blob"}


def test_one_rule_for_every_file_and_precise_reasons():
    gh = Blobs({"generated": b"header\x00binary", GRADLEW: "#!/bin/sh\nexec java\n", LATIN1: "caf\xe9".encode("latin-1")})
    assert asyncio.run(gh.source("o/r", item(GRADLEW, "100755"))).startswith("#!/bin/sh")
    for it, reason in ((item(BIG, size=MAX_SOURCE_BYTES + 1), "over the 128 KiB limit"),
                       (item(LINK, "120000"), "not a regular file (mode 120000)"),
                       (item("app/icon.png"), "binary file type"),
                       (item(".github/workflows/x.yml"), "protected path"),
                       (item("generated"), "unsafe formatting"),
                       (item(LATIN1), "not UTF-8 text")):
        with pytest.raises(SourceUnavailable) as exc:
            asyncio.run(gh.source("o/r", it))
        assert exc.value.path == it["path"] and reason in exc.value.reason
    assert unavailable(GRADLEW, item(GRADLEW, "100755")) is None


def test_commits_keep_an_executable_mode():
    sent = {}

    class Capture(GitHub):
        async def call(self, method, path, body=None):
            if "/git/ref/heads/" in path:
                return {"object": {"sha": "a" * 40}}
            if "/git/commits/" in path:
                return {"tree": {"sha": "b" * 40}}
            if path.endswith("/git/trees"):
                sent["tree"] = body["tree"]
                return {"sha": "c" * 40}
            return {"sha": "d" * 40}
    asyncio.run(Capture("token").commit_files("o/r", "agent/t1", "main", "m", [
        {"path": GRADLEW, "content": "#!/bin/sh\n", "mode": "100755"},
        {"path": "app/New.kt", "content": "class New"}, {"path": "x.kt", "content": "", "mode": "120000"}],
        expected="a" * 40))
    assert [e["mode"] for e in sent["tree"]] == ["100755", "100644", "100644"]


class MixedRepository(PegsRepository):
    """Pegs plus an executable wrapper, an oversized file, an undecodable file and a symlink."""
    def __init__(self):
        super().__init__()
        self.content.update({GRADLEW: "#!/bin/sh\nexec java -jar wrapper.jar\n", BIG: "x" * (MAX_SOURCE_BYTES + 10),
                             LATIN1: "startMatch caf\xe9".encode("latin-1"), LINK: "legacy.txt"})
        self.modes, self.sent = {GRADLEW: "100755", LINK: "120000"}, []

    async def snapshot(self, repo, sha_):
        return {p: item(p, self.modes.get(p, "100644"), len(c)) for p, c in self.content.items()}

    async def source(self, repo, it):  # the real rules and decoding
        return await Blobs(self.content).source(repo, it)

    async def commit_files(self, repo, branch, base, message, files, *, expected):
        self.sent.append(files)
        return await super().commit_files(repo, branch, base, message, files, expected=expected)


def test_unreadable_files_are_reported_and_the_worker_continues(tmp_path):
    github = MixedRepository()
    worker = Worker((lambda p: "developer agent" in p,
                     {"status": "need_context", "read": [GRADLEW, BIG, LATIN1, LINK, MATCH], "search": ["startMatch"]}),
                    (lambda p: "repository round 1" in p, {"status": "done", "summary": "Launcher and wrapper", "edits": [
                        FIX["edits"][0], {"path": GRADLEW, "old": "exec java", "new": "exec \"$JAVA\""}]}))
    client = relay(tmp_path, github, worker)
    with client:
        pid, project = start(client)
        wait_for(lambda: project()["status"] in {"done", "blocked"})
        assert project()["status"] == "done", project()["reason"]
        first, second = developer(worker)
        assert GRADLEW in first and BIG.rsplit("/", 1)[1] not in first  # executable listed; oversized not offered
        assert f"--- {GRADLEW}\n#!/bin/sh" in second and f"{MATCH}:2: fun startMatch()" in second
        assert f"{BIG}: unavailable ({MAX_SOURCE_BYTES + 10} bytes, over the 128 KiB limit)" in second
        assert f"{LINK}: unavailable (not a regular file (mode 120000))" in second
        assert f"{LATIN1}: unavailable (not UTF-8 text)" in second
        assert f"search skipped: {LATIN1} (not UTF-8 text)" in second
        modes = {f["path"]: f["mode"] for f in github.sent[-1]}
        assert modes == {MAIN: "100644", GRADLEW: "100755"}


def test_projects_blocked_by_the_old_file_check_resume_without_losing_work(tmp_path):
    github = PegsRepository()
    client = relay(tmp_path, github, Worker((lambda p: "developer agent" in p, FIX)))
    with client:
        pid, project = start(client)
        wait_for(lambda: project()["status"] == "done")
        client.post(f"/projects/{pid}/feedback", headers=OWNER_AUTH, json={"text": "Also show the deck"})
        wait_for(lambda: project()["status"] == "done" and len(project()["tasks"]) == 2)
    with sqlite3.connect(tmp_path / "relay.db") as db:  # as 0.9.3 left it: a request round hit gradlew
        data = json.loads(db.execute("SELECT data FROM autopilot_projects WHERE id=?", (pid,)).fetchone()[0])
        data["tasks"].append(dict(data["tasks"][1], id="t3", title="Owner feedback: Use the deck", status="working",
                                  attempts=1, pr=None, sha=None, branch="agent/t3-x", feedback=True))
        data.update(status="blocked", iterations=data["iterations"] + 1, next_task=4,
                    reason="Check project settings and GitHub. Expected a small regular source file")
        db.execute("UPDATE autopilot_projects SET data=? WHERE id=?", (json.dumps(data), pid))
        before = data["iterations"] - 1
    worker = Worker((lambda p: "Task t3:" in p, {"status": "done", "summary": "Deck", "files": [
        {"path": "app/src/main/kotlin/Deck.kt", "content": "class Deck"}]}))
    client = relay(tmp_path, github, worker)
    with client:
        wait_for(lambda: project()["status"] == "done" and project()["tasks"][2]["status"] == "done")
        final = project()
        assert [t["status"] for t in final["tasks"]] == ["done", "done", "done"] and final["tasks"][2]["attempts"] == 1
        assert final["iterations"] == before + 1 and [t["pr"] for t in final["tasks"][:2]] == [1, 2]
        assert any("Resumed automatically: executable, oversized" in e["text"] for e in final["events"])
