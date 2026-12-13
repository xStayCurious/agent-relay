"""HTTP integration smoke test against an already running Compose relay."""
import json
import os
import time
from uuid import uuid4

import httpx


def main():
    with httpx.Client(base_url="http://127.0.0.1:8765", trust_env=False) as client:
        client.headers["Authorization"] = "Bearer " + os.environ["RELAY_KEY"]
        for _ in range(50):
            try:
                if client.get("/health").status_code == 200:
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.2)
        else:
            raise AssertionError("Relay did not become healthy")
        assert client.get("/health", headers={"Authorization": ""}).status_code == 401
        assert client.get("/live", headers={"Authorization": ""}).status_code == 204
        uid = str(uuid4())
        body = {"id": uid, "project": "Example/Demo", "prompt": "Compose smoke"}
        response = client.post("/requests", json=body).raise_for_status().json()
        assert (response["id"], response["attempt"]) == (uid, 1)
        url = f"/requests/{uid}/events"
        with client.stream("GET", url, params={"attempt": 1}) as stream:
            first = json.loads(next(stream.raise_for_status().iter_lines()))
        assert first["status"] == "queued"
        resumed = client.get(url, params={"attempt": 1, "after": first["cursor"]}).raise_for_status()
        statuses = [event["status"] for line in resumed.iter_lines()
                    if "status" in (event := json.loads(line))]
        assert statuses == ["running", "completed"]
        assert client.post("/requests", json=body).raise_for_status().json()["status"] == "completed"


if __name__ == "__main__":
    main()
