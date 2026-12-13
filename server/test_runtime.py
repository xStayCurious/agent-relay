
import pytest

import dispatch
import main
from github_evidence import EvidenceError, GitHubReader
from runtime import load_registry, options, private_file
from test_phase2 import POLICY, PROJECT


def test_mock_factory_without_provider_configuration(tmp_path, monkeypatch):
    monkeypatch.setenv("RELAY_KEY", "1" * 64)
    monkeypatch.setenv("RELAY_DB", str(tmp_path / "db"))
    monkeypatch.delenv("RELAY_MODE", raising=False)
    monkeypatch.delenv("RELAY_ENABLE_LIVE", raising=False)
    assert main.factory() is not None


@pytest.mark.parametrize("mode", ["simulation", "role-check", "pilot", "typo"])
def test_deployment_missing_configuration_fails_closed(mode):
    with pytest.raises((ValueError, KeyError)):
        options({"RELAY_MODE": mode, "RELAY_KEY": "a" * 64})


def test_live_gate_cannot_be_used_by_simulation():
    with pytest.raises(ValueError, match="live execution gate"):
        options({"RELAY_MODE": "simulation", "RELAY_ENABLE_LIVE": "owner-approved"})


def test_secret_modes_and_symbolic_links(tmp_path):
    key = tmp_path / "key"
    key.write_text("mock-secret\n")
    key.chmod(0o440)
    assert private_file(key) == "mock-secret"
    link = tmp_path / "link"
    link.symlink_to(key)
    with pytest.raises(OSError):
        private_file(link)
    key.chmod(0o444)
    with pytest.raises(ValueError, match="Unsafe"):
        private_file(key)


def test_reader_rejects_other_repositories_or_traversal():
    reader = GitHubReader("placeholder", {"example/demo"})
    for path in ("repos/example/other", "repos/example/demo/../other", "repos/example/demo/%2e%2e/other",
                 "https://example.net/repos/example/demo", "repos/example/demo/\nwrong"):
        with pytest.raises(EvidenceError):
            reader.get(path)


def test_simulation_attempts_cannot_be_claimed_in_pilot_mode(tmp_path):
    from manager import Plan, approve_plan, policy_revision, save_plan
    from test_phase2 import PLAN
    from uuid import uuid4

    path = tmp_path / "db"
    main.initialize(path)
    plan = Plan.model_validate(PLAN)
    uid = str(uuid4())
    with dispatch.connect(path) as db:
        save_plan(db, uid, PROJECT, plan, POLICY, runtime_mode="simulation")
        approve_plan(db, uid, plan, POLICY)
    revisions = {PROJECT: policy_revision(POLICY)}
    assert dispatch.claim_work(path, "pilot", ("codex",), revisions=revisions, runtime_mode="pilot") is None
    assert dispatch.claim_work(path, "simulation", ("codex",), revisions=revisions, runtime_mode="simulation")


def test_registry_rejects_duplicate_repo_ids(tmp_path):
    import json

    raw = {"repository_id": 1, "base_branch": "main", "base_sha": "a" * 40,
           "allowed_roots": ["src"], "agents": ["codex"], "required_checks": {"test": 1},
           "result_author_ids": [1]}
    path = tmp_path / "projects.json"
    path.write_text(json.dumps({"projects": {"example/demo": raw, "example/second": raw}}))
    with pytest.raises(ValueError, match="Invalid project registry"):
        load_registry(path)


def test_role_probe_exposes_disabled_state_to_authorized_peer(tmp_path):
    import asyncio
    import os
    from role_ipc import exchange, service
    from dispatch_contract import NotSubmitted

    async def probe():
        path = tmp_path / "role.sock"
        uid = os.getuid()
        server = await asyncio.start_unix_server(
            service("dispatch", {"role_uid": uid, "relay_uid": uid, "enable_live": False}), path
        )
        async with server:
            assert await exchange(path, {"method": "probe"}) == {
                "role": "dispatch", "uid": uid, "relay_uid": uid, "enabled": False,
            }
            with pytest.raises(NotSubmitted):
                await exchange(path, {"method": "submit"})

    asyncio.run(probe())


@pytest.mark.parametrize("changes", [{"state": "closed"}, {"draft": True}, {"body": ""}, {"user": {"id": 999}}])
def test_result_pr_identity_is_rechecked_after_evidence_reads(changes):
    import github_evidence
    from dataclasses import replace
    from uuid import uuid4
    from dispatch_contract import DispatchSpec, spec_digest
    from test_phase2 import Reader, SHA

    class MutatingPR(Reader):
        reads = 0

        def get(self, path):
            current = super().get(path)
            if path.endswith("/pulls/1"):
                self.reads += 1
                if self.reads > 1:
                    return current | changes
            return current

    reader = MutatingPR()
    spec = DispatchSpec(str(uuid4()), str(uuid4()), PROJECT, POLICY.repository_id, "main", SHA,
                        "codex/branch", None, "", "Work", ("src/module.py",), (),
                        ("Check",), ("Test",), "codex")
    reader.spec = replace(spec, spec_digest=spec_digest(spec))
    with pytest.raises(EvidenceError, match="identity changed"):
        github_evidence.verify(reader, reader.spec, POLICY, 1)


def test_pilot_planning_requires_owner_but_simulation_can_propose(tmp_path):
    from fastapi.testclient import TestClient
    from test_main import AUTH, BODY, KEY
    from test_phase2 import OWNER, OWNER_AUTH, PLAN
    from manager import Plan

    class Planner:
        async def propose(self, project, prompt, policy):
            return Plan.model_validate(PLAN)

    shared = {"planner": Planner(), "projects": {PROJECT: POLICY}, "owner_key": OWNER}
    with TestClient(main.create_app(tmp_path / "pilot", KEY, runtime_mode="pilot", **shared)) as client:
        assert client.post("/plans", json=BODY, headers=AUTH).status_code == 403
        assert client.post("/plans", json=BODY, headers=OWNER_AUTH).status_code == 201
    with TestClient(main.create_app(tmp_path / "simulation", KEY, runtime_mode="simulation", **shared)) as client:
        assert client.post("/plans", json=BODY, headers=AUTH).status_code == 201


def test_dispatcher_rejects_a_pat_before_github_client_construction(tmp_path, monkeypatch):
    from role_ipc import make_dispatcher

    (tmp_path / "dispatch-token").write_text("ghp_this-is-a-pat")
    (tmp_path / "target-read-token").write_text("ghs_123456789012345")
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(tmp_path))
    with pytest.raises(ValueError, match="installation tokens"):
        make_dispatcher({})
