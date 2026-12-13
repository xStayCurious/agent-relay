"""Check the packaged Compose orchestration API using the Android request shape."""

import os
import time
from uuid import uuid4

import httpx


def main():
    relay = {"Authorization": "Bearer " + os.environ["TEST_RELAY_KEY"]}
    owner = {"X-AgentRelay-Owner-Key": os.environ["TEST_RELAY_OWNER_KEY"]}
    with httpx.Client(base_url="http://127.0.0.1:8765", trust_env=False, headers=relay) as client:
        assert client.get("/live").status_code == 204
        uid = str(uuid4())
        plan = {"id": uid, "project": "xStayCurious/Agent-Relay",
                "prompt": "Add an acceptance check for the orchestration pipeline."}
        assert client.post("/plans", json=plan | {"prompt": "Fake\u202etest"}).status_code == 422
        proposal = client.post("/plans", json=plan).raise_for_status().json()
        assert "SIMULATION" in proposal["plan"]["objective"]
        assert proposal == client.post("/plans", json=plan).raise_for_status().json()
        assert proposal["plan"]["tasks"][1]["dependencies"] == ["codex-task"]
        endpoint = f"/plans/{uid}"
        assert client.get(endpoint).json()["tasks"] == []
        approval = f"{endpoint}/approve/{proposal['digest']}"
        assert client.post(approval).status_code == 403
        assert client.post(approval, headers=owner | {"Authorization": ""}).status_code == 401
        assert client.post(approval, headers=owner).raise_for_status().json()["tasks"].keys() == {
            "codex-task", "claude-task"
        }
        first = client.get(endpoint).raise_for_status().json()
        assert {task["name"]: task["status"] for task in first["tasks"]}["claude-task"] == "blocked"
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            view = client.get(endpoint).raise_for_status().json()
            assert view["simulated"] is True
            assert all(task["pr"] is None for task in view["tasks"])
            if all(task["status"] == "completed" for task in view["tasks"]):
                assert all(len(task["head_sha"]) == 40 for task in view["tasks"])
                assert len({task["head_sha"] for task in view["tasks"]}) == 2
                return
            time.sleep(0.15)
        raise AssertionError("Simulated providers or dependency progression did not complete")


if __name__ == "__main__":
    main()
