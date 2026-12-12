from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from main import create_app

KEY = "a" * 64
AUTH = {"Authorization": f"Bearer {KEY}"}
BODY = {"id": str(uuid4()), "project": "example/demo", "prompt": "Check build"}
URL = f"/requests/{BODY['id']}/events"


def test_boundaries(tmp_path):
    with pytest.raises(ValueError):
        create_app(":memory:", "")
    with TestClient(create_app(tmp_path / "db", KEY)) as client:
        assert client.post("/requests", json=BODY).status_code == 401
        assert client.get(URL, headers={"Authorization": "Bearer bad"}).status_code == 401
        client.headers.update(AUTH)
        assert client.get(URL).status_code == 404
        assert client.post("/requests", json=dict(BODY, prompt=" ")).status_code == 422


def test_replay_and_deduplication(tmp_path):
    for _ in range(2):
        with TestClient(create_app(tmp_path / "db", KEY), headers=AUTH) as client:
            assert client.post("/requests", json=BODY).json()["id"] == BODY["id"]
            assert client.post("/requests", json=dict(BODY, project="other/repo")).status_code == 409
            assert client.get(URL).text.splitlines() == [
                '{"status": "queued"}', '{"status": "running"}', '{"status": "completed"}'
            ]
            assert client.post("/requests", json=BODY).json()["status"] == "completed"


def test_restart(tmp_path):
    with TestClient(create_app(tmp_path / "db", KEY), headers=AUTH) as client:
        assert client.post("/requests", json=BODY).json()["status"] == "queued"
    with TestClient(create_app(tmp_path / "db", KEY), headers=AUTH) as client:
        assert client.get(URL).text.endswith('{"status": "completed"}\n')
