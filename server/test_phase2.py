import asyncio
import json
import multiprocessing
import os
import signal
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import dispatch
import main
import manager
from codex_cli import CLIError, CodexCLI, CodexCloud
from dispatch_contract import DispatchSpec, ExternalRef, NotSubmitted, ReconciliationStatus, spec_digest
from test_main import AUTH, BODY, KEY, wait_for

OWNER = "d" * 64
OWNER_AUTH = AUTH | {"X-AgentRelay-Owner-Key": OWNER}
SHA = "a" * 40
RESULT = "b" * 40
THREAD = "b4d153ec-1dba-45c7-9e40-0a589668536d"
POLICY = manager.ProjectPolicy(12, "main", SHA, ("src",), frozenset({"codex"}), (("test", 4),), frozenset({7}))
PROJECT = "example/demo"
REVISIONS = {PROJECT: manager.policy_revision(POLICY)}
TASK = {"id": "build", "objective": "Build feature", "agent": "codex", "dependencies": [],
        "allowed_paths": ["src/module.py"], "acceptance_criteria": ["Feature works"],
        "testing": ["Run existing tests"]}
PLAN = {"project": PROJECT, "objective": "Add feature", "requirements": ["Keep compatibility"],
        "tasks": [TASK], "integration_order": ["build"]}


def seed(path):
    main.initialize(path)
    plan = manager.Plan.model_validate(PLAN)
    with dispatch.connect(path) as db:
        plan_id = str(uuid4())
        manager.save_plan(db, plan_id, PROJECT, plan, POLICY)
        return manager.approve_plan(db, plan_id, plan, POLICY)["build"]


def test_atomic_lease_expiration_and_stale_workers(tmp_path):
    path = tmp_path / "relay.db"
    seed(path)
    with ThreadPoolExecutor(10) as pool:
        claimed = list(pool.map(lambda i: dispatch.claim_work(path, str(i), ("codex",), revisions=REVISIONS, now=10), range(10)))
    first, = [work for work in claimed if work]
    after_expiry = 11 + dispatch.LEASE_SECONDS
    next_claim = dispatch.claim_work(path, "next", ("codex",), revisions=REVISIONS, now=after_expiry)
    assert first.attempt_id == next_claim.attempt_id
    assert not dispatch.fence(path, first, now=after_expiry)
    assert dispatch.fence(path, next_claim, now=after_expiry)
    assert not dispatch.fence(path, next_claim, now=after_expiry)
    assert dispatch.claim_work(path, "another", ("codex",), revisions=REVISIONS, now=after_expiry + dispatch.LEASE_SECONDS) is None
    assert not dispatch.finish(path, next_claim, "submitted", ExternalRef("codex_thread", THREAD),
                               now=after_expiry + dispatch.LEASE_SECONDS)
    with dispatch.connect(path) as db:
        assert db.execute("SELECT status FROM events ORDER BY rowid").fetchall() == [
            ("queued",), ("running",), ("unknown",)
        ]


def crash_worker(path, marker, stage):
    with dispatch.instance_lock(path):
        claim = dispatch.claim_work(path, "crashed", ("codex",), revisions=REVISIONS)
        if stage != "pre_fence":
            assert dispatch.fence(path, claim)
        if stage == "post_submit":
            marker.write_text(claim.attempt_id)
            dispatch.remember_reference(path, claim, ExternalRef("codex_thread", THREAD))
        os.kill(os.getpid(), signal.SIGKILL)


@pytest.mark.parametrize("stage", ["pre_fence", "post_fence", "post_submit"])
def test_process_death_at_submission_boundary(tmp_path, stage):
    path = tmp_path / "relay.db"
    marker = tmp_path / "cloud-submission"
    uid = seed(path)
    process = multiprocessing.get_context("spawn").Process(target=crash_worker, args=(path, marker, stage))
    process.start()
    process.join(timeout=10)
    if process.is_alive():
        process.kill()
        process.join()
    assert process.exitcode == -signal.SIGKILL

    class Adapter:
        calls = 0

        async def submit(self, spec):
            self.calls += 1
            return ExternalRef("codex_thread", THREAD)

    adapter = Adapter()
    with TestClient(main.create_app(path, KEY, owner_key=OWNER, projects={PROJECT: POLICY}, adapters={"codex": adapter}), headers=OWNER_AUTH) as client:
        body = client.get(f"/requests/{uid}/events").raise_for_status().text
        events = [json.loads(line) for line in body.splitlines()]
        assert [item["status"] for item in events] == [
            "queued", "running", "submitted" if stage == "pre_fence" else "unknown"
        ]
        assert adapter.calls == (1 if stage == "pre_fence" else 0)
        if stage == "post_submit":
            attempt = marker.read_text()
            assert client.get(f"/executions/{uid}/{attempt}").json() == {
                "status": "unknown", "reference": {"kind": "codex_thread", "identifier": THREAD}
            }
        with pytest.raises(RuntimeError, match="Another relay"):
            with TestClient(main.create_app(path, KEY)):
                pytest.fail("a second instance acquired the lock")


def fake_cli(tmp_path, script, *, timeout=10):
    exe = tmp_path / "codex"
    exe.write_text(f"#!{sys.executable}\nimport json, os, sys, time\n"
                   "from pathlib import Path\n"
                   "if sys.argv[1:] == ['--version']:\n"
                   "    print('codex-cli 0.177.4')\n"
                   "    raise SystemExit\n"
                   "if sys.argv[-2:] == ['login', 'status']:\n"
                   "    print('Logged in using ChatGPT', file=sys.stderr)\n"
                   "    raise SystemExit\n" + script)
    exe.chmod(0o700)
    return CodexCLI(exe, tmp_path, tmp_path, enabled=True, timeout=timeout, simulation=True)


def test_codex_adapter_argv_events_resume_and_credentials(tmp_path, monkeypatch):
    for name in ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN", "RELAY_KEY", "GH_TOKEN"):
        monkeypatch.setenv(name, "must-not-inherit")
    payload = (
        "assert set(os.environ) <= {'HOME','CODEX_HOME','PATH','LANG','LC_CTYPE'}\n"
        "with open('calls', 'a') as calls:\n"
        "    calls.write(json.dumps([sys.argv[1:], sys.stdin.read()]) + '\\n')\n"
        f"print(json.dumps({{'type':'thread.started','thread_id':{THREAD!r}}}), flush=True)\n"
        "print(json.dumps({'type':'turn.completed'}))\n"
    )
    cli = fake_cli(tmp_path, payload)
    adapter = CodexCloud(cli, {12: "approved-env"})
    spec = DispatchSpec(str(uuid4()), str(uuid4()), PROJECT, 12, "main", SHA,
                        "agentrelay/result", None, "", "$(touch unwanted)", ("src",), (), ("Works",), ("Test",), "codex")
    spec = replace(spec, spec_digest=spec_digest(spec))
    observed, refs = [], []
    ref = asyncio.run(adapter.submit_observed(spec, observe=observed.append, remember=refs.append))
    assert refs == [ref] == [ExternalRef("codex_thread", THREAD)]
    assert [event["type"] for event in observed] == ["thread.started", "turn.completed"]
    assert asyncio.run(adapter.reconcile(spec, ref)).status is ReconciliationStatus.INDETERMINATE
    asyncio.run(adapter.follow_up(ref, "--env other"))
    first, second = [json.loads(line) for line in (tmp_path / "calls").read_text().splitlines()]
    assert first[0] == ["exec", "-c", 'cli_auth_credentials_store="file"', "--cloud", "--env", "approved-env", "--skip-git-repo-check", "--json", "-"]
    assert "$(touch unwanted)" in first[1]
    assert second == [["exec", "--cloud", "--skip-git-repo-check", "--json", "-c", 'cli_auth_credentials_store="file"',
                       "resume", THREAD, "-"], "--env other"]
    assert not (tmp_path / "unwanted").exists()
    with pytest.raises(NotSubmitted, match="preflight"):
        asyncio.run(CodexCloud(replace(cli, enabled=False), {12: "approved-env"}).submit(spec))


def test_lost_submission_response_is_never_dispatched_again(tmp_path):
    path = tmp_path / "relay.db"
    uid = seed(path)
    cli = fake_cli(tmp_path, "Path('submission').open('a').write('accepted\\n')\nraise SystemExit(1)\n")
    adapter = CodexCloud(cli, {12: "env"})
    for _ in range(2):
        with TestClient(main.create_app(path, KEY, owner_key=OWNER, projects={PROJECT: POLICY}, adapters={"codex": adapter}), headers=OWNER_AUTH) as client:
            events = [json.loads(line) for line in client.get(f"/requests/{uid}/events").text.splitlines()]
            assert [event["status"] for event in events] == ["queued", "running", "unknown"]
            route = f"/executions/{uid}/{events[-1]['attempt_id']}"
            assert client.post(route + "/reconcile").json()["status"] == "unknown"
            assert client.post(f"/requests/{uid}/attempts/1/retry").status_code == 409
            assert (tmp_path / "submission").read_text() == "accepted\n"


@pytest.mark.parametrize("change", [
    {"project": "other/project"},
    {"tasks": [TASK | {"agent": "claude"}]},
    {"tasks": [TASK | {"allowed_paths": ["src/../secrets"]}]},
    {"tasks": [TASK | {"allowed_paths": ["src-other/file"]}]},
    {"tasks": [TASK | {"dependencies": ["build"]}]},
    {"integration_order": []},
    {"tasks": [TASK | {"command": "sh"}]},
])
def test_manager_policy_rejects_invalid_proposals(change):
    with pytest.raises(ValueError):
        manager.validate(manager.Plan.model_validate(PLAN | change), PROJECT, POLICY)


class Reader:
    def __init__(self):
        self.spec = None
        self.rename = None
        self.head = RESULT
        self.check_sha = RESULT

    def get(self, path):
        if "check-runs" in path:
            return {"total_count": 1, "check_runs": [
                {"name": "test", "app": {"id": 4}, "head_sha": self.check_sha, "conclusion": "success"}
            ]}
        if path == "repos/example/demo":
            return {"id": 12}
        if "/compare/" in path:
            return {"status": "ahead", "merge_base_commit": {"sha": path.split("/compare/")[1].split("...")[0]}}
        if "/git/ref/" in path:
            return {"object": {"sha": self.head}}
        if "/files?" in path:
            file = {"filename": "src/module.py"}
            if self.rename:
                file["previous_filename"] = self.rename
            return [file]
        spec = self.spec
        return {"base": {"repo": {"id": 12}, "ref": "main", "sha": spec.base_sha},
                "head": {"repo": {"id": 12}, "ref": spec.result_branch, "sha": self.head},
                "body": f"Task: {spec.task_id}\nAttempt: {spec.attempt_id}\nSpec: {spec.spec_digest}",
                "state": "open", "draft": False, "changed_files": 1, "user": {"id": 7}}


def test_plan_review_approval_dependency_and_github_verification(tmp_path):
    tests = TASK | {"id": "validate", "dependencies": ["build"]}
    full = PLAN | {"tasks": [TASK, tests], "integration_order": ["build", "validate"]}
    cli = fake_cli(tmp_path, f"plan = {full!r}\n"
                   "assert '--sandbox' in sys.argv and '--output-schema' in sys.argv\n"
                   "assert {'shell_tool', 'unified_exec', 'hooks', 'apps'} <= set(sys.argv)\n"
                   "assert 'request' in sys.stdin.read()\n"
                   "Path(sys.argv[sys.argv.index('--output-last-message') + 1]).write_text(json.dumps(plan))\n")
    reader = Reader()
    calls = []

    class Adapter:
        async def submit(self, spec):
            calls.append(spec)
            return ExternalRef("codex_thread", spec.attempt_id)

    path = tmp_path / "relay.db"
    with TestClient(main.create_app(path, KEY, planner=manager.CodexManager(cli),
                                    projects={PROJECT: POLICY}, adapters={"codex": Adapter()}, owner_key=OWNER,
                                    github=reader)) as client:
        assert client.get("/live").status_code == 204
        assert client.post("/plans", json=BODY).status_code == 401
        client.headers.update(AUTH)
        assert client.post("/plans", json=BODY | {"project": "other/project"}).status_code == 403
        proposal = client.post("/plans", json=BODY).raise_for_status().json()
        assert proposal["plan"] == full
        with dispatch.connect(path) as db:
            assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
        url = f"/plans/{proposal['id']}/approve/"
        assert client.post(url + proposal["digest"]).status_code == 403
        client.headers.update(OWNER_AUTH)
        assert client.post(url + "wrong").status_code == 409
        with ThreadPoolExecutor(4) as pool:
            approvals = list(pool.map(lambda _: client.post(url + proposal["digest"]).raise_for_status().json(), range(4)))
        assert all(reply == approvals[0] for reply in approvals)
        uid = approvals[0]["tasks"]["build"]
        wait_for(lambda: len(calls) == 1)
        reader.spec = calls[0]
        route = f"/executions/{uid}/{reader.spec.attempt_id}"
        wait_for(lambda: client.get(route).json()["status"] == "submitted")
        reader.check_sha = SHA
        assert client.post(route + "/verify/1").status_code == 409
        reader.check_sha = RESULT
        reader.rename = "outside/file"
        assert client.post(route + "/verify/1").status_code == 409
        assert len(calls) == 1
        reader.rename = None
        for _ in range(2):
            assert client.post(route + "/verify/1").json() == {"status": "completed", "head_sha": RESULT}
        assert client.get(f"/plans/{proposal['id']}").json()["tasks"][1]["status"] == "blocked"
        uid2 = approvals[0]["tasks"]["validate"]
        base_route = f"/tasks/{uid2}/base/{RESULT}/{uuid4()}"
        assert client.post(base_route).status_code == 200
        wait_for(lambda: len(calls) == 2)
        assert calls[1].base_sha == RESULT
        with dispatch.connect(path) as db:
            assert db.execute("SELECT COUNT(*) FROM events WHERE status='completed'").fetchone()[0] == 1


def test_codex_follow_up_lost_response_blocks_replay_and_successors(tmp_path):
    path = tmp_path / "relay.db"
    uid = seed(path)
    cli = fake_cli(tmp_path,
                   "if 'resume' in sys.argv:\n"
                   "    Path('follow-ups').open('a').write('accepted\\n')\n"
                   "    raise SystemExit(1)\n"
                   f"print(json.dumps({{'type':'thread.started','thread_id':{THREAD!r}}}))\n")
    adapter = CodexCloud(cli, {12: "env"})
    once = str(uuid4())
    for _ in range(2):
        with TestClient(main.create_app(path, KEY, owner_key=OWNER, projects={PROJECT: POLICY}, adapters={"codex": adapter}), headers=OWNER_AUTH) as client:
            events = [json.loads(line) for line in client.get(f"/requests/{uid}/events").text.splitlines()]
            endpoint = f"/executions/{uid}/{events[-1]['attempt_id']}/follow-ups/"
            assert client.post(endpoint + once, json={"prompt": "Add test"}).json() == {"status": "unknown"}
            assert client.post(endpoint + once, json={"prompt": "Other"}).status_code == 409
            assert client.post(endpoint + str(uuid4()), json={"prompt": "Retry?"}).status_code == 409
            assert (tmp_path / "follow-ups").read_text() == "accepted\n"


def test_cli_timeout_and_output_limits(tmp_path):
    with pytest.raises(CLIError):
        asyncio.run(fake_cli(tmp_path, "time.sleep(30)\n", timeout=0.1).run(("exec",)))
    with pytest.raises(CLIError, match="limit"):
        asyncio.run(fake_cli(tmp_path, "for _ in range(200): print('x' * 8192)\n").run(("exec",)))


def test_policy_change_blocks_an_approved_dispatch(tmp_path):
    path = tmp_path / "relay.db"
    seed(path)
    changed = replace(POLICY, allowed_roots=("different",))
    revisions = {PROJECT: manager.policy_revision(changed)}
    assert dispatch.claim_work(path, "worker", ("codex",), revisions=revisions) is None
    assert dispatch.claim_work(path, "worker", ("codex",), revisions=REVISIONS) is not None


def test_codex_rejects_local_api_key_login(tmp_path):
    cli = fake_cli(tmp_path, "raise AssertionError('must not run work')\n")
    cli.executable.write_text(cli.executable.read_text().replace(
        "Logged in using ChatGPT", "API key configured - sk-proj-…"
    ))
    with pytest.raises(CLIError, match="ChatGPT"):
        asyncio.run(cli.verify_account())


def test_audited_owner_recovery_creates_new_attempt_and_branch(tmp_path):
    path = tmp_path / "relay.db"
    uid = seed(path)
    calls = []

    class Uncertain:
        async def submit(self, spec):
            calls.append(spec)
            raise TimeoutError

    with TestClient(main.create_app(path, KEY, owner_key=OWNER, projects={PROJECT: POLICY},
                                    adapters={"codex": Uncertain()}), headers=AUTH) as client:
        endpoint = f"/requests/{uid}/events"
        events = [json.loads(line) for line in client.get(endpoint).text.splitlines()]
        old = events[-1]["attempt_id"]
        route = f"/executions/{uid}/{old}/replace/{uuid4()}"
        body = {"prompt": "Checked Cloud UI and GitHub for the old attempt"}
        assert client.post(route, json=body).status_code == 403
        for _ in range(2):
            assert client.post(route, json=body, headers=OWNER_AUTH).json() == {"attempt": 2}
        new_events = [json.loads(line) for line in client.get(endpoint + "?attempt=2").text.splitlines()]
        assert new_events[-1]["attempt_id"] != old
        assert calls[0].result_branch != calls[1].result_branch
        assert calls[0].spec_digest != calls[1].spec_digest
        with dispatch.connect(path) as db:
            assert db.execute("SELECT actor,subject FROM owner_actions").fetchall() == [
                ("configured-owner", old)
            ]


def test_two_provider_workflow_through_phone_api(tmp_path):
    from dispatch_contract import Reconciliation, spec_document, specification_path
    from github_dispatch import SpecPublisher

    path = tmp_path / "relay.db"
    second = TASK | {"id": "claude-test", "agent": "claude", "dependencies": ["build"]}
    full = PLAN | {"tasks": [TASK, second], "integration_order": ["build", "claude-test"]}
    policy = replace(POLICY, agents=frozenset({"codex", "claude"}))
    root = tmp_path / "cli"
    root.mkdir()
    cli = fake_cli(root,
                   f"plan = {full!r}\n"
                   "if '--output-last-message' in sys.argv:\n"
                   "    Path(sys.argv[sys.argv.index('--output-last-message') + 1]).write_text(json.dumps(plan))\n"
                   "else:\n"
                   f"    print(json.dumps({{'type':'thread.started','thread_id':{THREAD!r}}}))\n")
    reader = Reader()
    git_commit = "c" * 40
    stored = {}

    class DispatchRepository:
        async def get_ref(self, repository, ref):
            assert repository == 100 and ref == "heads/main"
            return git_commit

        async def get_file(self, repository, path, ref):
            return stored.get(path)

        async def put_file(self, repository, branch, path, content, message):
            assert repository == 100 and branch == "main" and path not in stored
            stored[path] = content
            return git_commit

        async def is_ancestor(self, repository, ancestor, descendant):
            return ancestor == descendant == git_commit

    class SimulatedClaudeTrigger:
        spec = None
        calls = 0

        async def submit(self, spec):
            self.calls += 1
            self.spec = spec
            from dispatch_contract import validate_spec

            validate_spec(spec, published=True)
            assert spec.spec_sha == git_commit
            assert stored[specification_path(spec)] == spec_document(spec)
            raise TimeoutError("Simulated GitHub lost the PR response")

        async def reconcile(self, spec, reference):
            assert spec == self.spec
            return Reconciliation(ReconciliationStatus.FOUND, ExternalRef("github_dispatch_pr", "100:7"))

    claude = SimulatedClaudeTrigger()
    adapters = {"codex": CodexCloud(cli, {12: "env"}), "claude": claude}
    with TestClient(main.create_app(path, KEY, planner=manager.CodexManager(cli),
                                    owner_key=OWNER, projects={PROJECT: policy}, adapters=adapters,
                                    github=reader, publisher=SpecPublisher(DispatchRepository(), 100, "main")),
                    headers=OWNER_AUTH) as client:
        proposal = client.post("/plans", json=BODY).raise_for_status().json()
        assert client.post("/plans", json=BODY).json() == proposal
        assert client.post("/plans", json=BODY | {"prompt": "Wrong replay"}).status_code == 409
        plan_url = f"/plans/{proposal['id']}"
        tasks = client.post(f"{plan_url}/approve/{proposal['digest']}").raise_for_status().json()["tasks"]
        first = tasks["build"]
        events = [json.loads(line) for line in client.get(f"/requests/{first}/events").text.splitlines()]
        assert events[-1]["status"] == "submitted"
        with dispatch.connect(path) as db:
            stored_spec = dispatch.get_attempt(db, first, events[-1]["attempt_id"])[-1]
        from owner_actions import decode_spec

        reader.spec = decode_spec(stored_spec, events[-1]["attempt_id"])
        endpoint = f"/executions/{first}/{reader.spec.attempt_id}"
        client.post(endpoint + "/verify/1").raise_for_status()
        later = tasks["claude-test"]
        client.post(f"/tasks/{later}/base/{RESULT}/{uuid4()}").raise_for_status()
        events = [json.loads(line) for line in client.get(f"/requests/{later}/events").text.splitlines()]
        assert events[-1]["status"] == "unknown"
        endpoint = f"/executions/{later}/{events[-1]['attempt_id']}"
        assert client.post(endpoint + "/reconcile").json()["reference"]["identifier"] == "100:7"
        assert claude.calls == 1
        reader.spec = claude.spec
        reader.check_sha = RESULT
        # Evidence fixture needs a distinct result head for a task based on RESULT.
        reader.head = "e" * 40
        reader.check_sha = reader.head
        assert client.post(endpoint + "/verify/2").raise_for_status().json()["status"] == "completed"
        assert all(item["status"] == "completed" for item in client.get(plan_url).json()["tasks"])


def test_role_socket_rejects_untrusted_peer(tmp_path):
    from role_ipc import exchange, service

    async def probe():
        config = {
            "relay_uid": os.getuid() + 1,
            "role_uid": os.getuid() + 2,
            "binary": str(tmp_path / "never-executed"),
            "home": str(tmp_path),
            "cwd": str(tmp_path),
            "binary_sha256": "a" * 64,
            "enable_live": True,
        }
        path = tmp_path / "role.sock"
        srv = await asyncio.start_unix_server(service("manager", config), path)
        async with srv:
            with pytest.raises(NotSubmitted):
                await exchange(path, {"method": "propose", "prompt": "must be denied"})

    asyncio.run(probe())
