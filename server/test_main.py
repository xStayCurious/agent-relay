import asyncio
import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import main
from main import create_app
from projects import resolve_checkout

KEY = "a" * 64
AUTH = {"Authorization": f"Bearer {KEY}"}
BODY = {"id": str(uuid4()), "project": "example/demo", "prompt": "Check build"}
URL = f"/requests/{BODY['id']}/events"
RETRY = f"/requests/{BODY['id']}/attempts/1/retry"


def events(client, **params):
    response = client.get(URL, params=params)
    response.raise_for_status()
    return [json.loads(line) for line in response.iter_lines()]


def wait_for(check):
    deadline = time.monotonic() + 5
    while not check():
        assert time.monotonic() < deadline, "Timed out waiting for worker"
        time.sleep(0.02)


def test_boundaries(tmp_path):
    with pytest.raises(ValueError):
        create_app(":memory:", "")
    with TestClient(create_app(tmp_path / "db", KEY)) as client:
        assert client.post("/requests", json=BODY).status_code == 401
        assert client.get(URL, headers={"Authorization": "Bearer bad"}).status_code == 401
        client.headers.update(AUTH)
        assert client.get(URL).status_code == 404
        for fields in ({"prompt": " "}, {"prompt": "x" * 4001}, {"id": "not-a-uuid"}):
            assert client.post("/requests", json=BODY | fields).status_code == 422
        assert client.post("/requests", json=BODY | {"prompt": "x" * 4000}).status_code == 200
        assert client.post("/requests", content=b" " * 65537).status_code == 413


@pytest.mark.parametrize("name", [
    "../..", "./.", "a/b.git", "a/b.GiT", "é/é", "a/ｂ", " a/b", "a/b\n", "a/b\x00",
    "a/../b", "a/b.", "a/.b", "a//b", "/b", "a/", "a/b%2e", "a\\b/c", "a:b/c", "-a/b",
    "a-/b", "a--b/c", "a_b/c", "a" * 40 + "/b", "a/" + "b" * 101,
])
def test_unsafe_projects(tmp_path, name):
    with TestClient(create_app(tmp_path / "db", KEY), headers=AUTH) as client:
        assert client.post("/requests", json=BODY | {"project": name}).status_code == 422


def test_checkout_containment(tmp_path):
    root = tmp_path / "checkouts"
    root.mkdir()
    inside = root / "valid"
    inside.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "escape").symlink_to(outside, target_is_directory=True)
    (root / "file").touch()
    assert resolve_checkout(root, inside) == inside
    for path in (outside, root / "escape", root / "../outside", root, root / "file"):
        with pytest.raises(ValueError):
            resolve_checkout(root, path)


def test_concurrent_submit_and_replay(tmp_path):
    with TestClient(create_app(tmp_path / "db", KEY), headers=AUTH) as client:
        assert client.post("/requests", json=BODY).status_code == 200
        with ThreadPoolExecutor(4) as pool:
            codes = list(pool.map(lambda project: client.post(
                "/requests", json=BODY | {"project": project}).status_code,
                ["Example/Demo", "example/demo", "other/repo", "example/demo"]))
        assert codes == [200, 200, 409, 200]
        first = events(client)
        assert [item["status"] for item in first] == ["queued", "running", "completed"]
        assert events(client, attempt=1, after=first[0]["cursor"]) == first[1:]
        assert events(client, attempt=1, after=first[-1]["cursor"]) == []
        assert client.get(URL, params={"after": 9999}).status_code == 400
    with TestClient(create_app(tmp_path / "db", KEY), headers=AUTH) as client:
        assert events(client) == first


def test_retry_after_failure(tmp_path):
    class Provider:
        calls = 0

        async def run(self, request):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("simulated failure")

    provider = Provider()
    with TestClient(create_app(tmp_path / "db", KEY, provider), headers=AUTH) as client:
        assert client.post(RETRY).status_code == 404
        client.post("/requests", json=BODY).raise_for_status()
        failed = events(client)
        assert [item["status"] for item in failed] == ["queued", "running", "failed"]
        assert client.post("/requests", json=BODY).json()["status"] == "failed"
        with ThreadPoolExecutor(4) as pool:
            replies = list(pool.map(lambda _: client.post(RETRY).raise_for_status().json(), range(4)))
        assert {(reply["id"], reply["attempt"]) for reply in replies} == {(BODY["id"], 2)}
        assert [item["status"] for item in events(client, attempt=2)] == [
            "queued", "running", "completed"
        ]
        assert events(client, attempt=1) == failed
        assert client.post(RETRY).json()["status"] == "completed"
        assert client.post(RETRY.replace("/1/", "/2/")).status_code == 409
        assert provider.calls == 2


@pytest.mark.parametrize("operation", ["pick_work", "finish_work"])
def test_worker_recovers_from_sqlite_error(tmp_path, monkeypatch, caplog, operation):
    blocked = False
    actual = getattr(main, operation)

    def fail(path, *args):
        if blocked:
            raise sqlite3.OperationalError("database is locked")
        return actual(path, *args)

    monkeypatch.setattr(main, operation, fail)

    class Provider:
        calls = 0

        async def run(self, request):
            self.calls += 1
            if operation == "finish_work":
                await asyncio.sleep(0.15)

    path = tmp_path / "db"
    provider = Provider()
    with TestClient(create_app(path, KEY, provider), headers=AUTH) as client:
        client.post("/requests", json=BODY).raise_for_status()
        blocked = True
        wait_for(lambda: client.get("/health").status_code == 503)
        assert client.post("/requests", json=BODY).status_code == 503
        blocked = False
        wait_for(lambda: client.get("/health").status_code == 200)
        assert [row["status"] for row in events(client)] == ["queued", "running", "completed"]
        assert provider.calls == 1
        assert "database operation failed" in caplog.text
        if operation == "pick_work":
            assert client.post("/requests", json=BODY | {"id": str(uuid4())}).status_code == 200
            wait_for(lambda: provider.calls == 2)


def test_restart_while_running_and_heartbeat(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "HEARTBEAT_SECONDS", 0.01)

    class Slow:
        started = False

        async def run(self, request):
            self.started = True
            await asyncio.sleep(60)

    path = tmp_path / "db"
    slow = Slow()
    with TestClient(create_app(path, KEY, slow), headers=AUTH) as client:
        client.post("/requests", json=BODY).raise_for_status()
        wait_for(lambda: slow.started)
    with TestClient(create_app(path, KEY), headers=AUTH) as client:
        rows = events(client)
        assert {"type": "heartbeat"} in rows
        assert [row["status"] for row in rows if "status" in row] == [
            "queued", "running", "completed"
        ]
        assert all(row.get("attempt", 1) == 1 for row in rows)


def test_existing_database_migrates(tmp_path):
    path = tmp_path / "legacy"
    with main.connect(path) as db:
        db.executescript("""
            CREATE TABLE requests(id TEXT PRIMARY KEY, project TEXT, prompt TEXT);
            CREATE TABLE tasks(id TEXT PRIMARY KEY, status TEXT);
            CREATE TABLE events(id TEXT, status TEXT);
        """)
        db.execute("INSERT INTO requests VALUES (?,?,?)",
                   (BODY["id"], BODY["project"].upper(), BODY["prompt"]))
        db.execute("INSERT INTO tasks VALUES (?, 'completed')", (BODY["id"],))
        db.execute("INSERT INTO events VALUES (?, 'completed')", (BODY["id"],))
    with TestClient(create_app(path, KEY), headers=AUTH) as client:
        assert client.post("/requests", json=BODY).json()["attempt"] == 1
        assert events(client) == [{"attempt": 1, "cursor": 1, "status": "completed"}]
