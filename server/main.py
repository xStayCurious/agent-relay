import asyncio
import json
import logging
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from typing import Annotated, Protocol
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Path, Query, Request as HttpRequest
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, StringConstraints, ValidationError, field_validator

import dispatch
import manager
import owner_actions
from codex_cli import CLIError, CodexCloud
from role_ipc import CodexClient
from dispatch import connect, transition
from dispatch_contract import (NotSubmitted, Reconciliation, ReconciliationStatus, SubmissionUncertain,
                               validate_reference, validate_spec)
from github_evidence import EvidenceError, verify, verify_dependency_base
from projects import canonical_project

LOG = logging.getLogger("uvicorn.error")
TERMINAL = {"completed", "failed", "unknown", "submitted", "blocked"}
HEARTBEAT_SECONDS = 5
POLL_SECONDS = 0.1
MAX_BODY_BYTES = 64 * 1024


class Request(BaseModel):
    id: UUID
    project: str
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]

    _project = field_validator("project")(canonical_project)


class FollowUp(manager.StrictModel):
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class Provider(Protocol):
    async def run(self, request: Request) -> None: ...


class Mock:
    async def run(self, request: Request) -> None:
        await asyncio.sleep(0.6)


def initialize(path):
    with connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY, project TEXT, prompt TEXT);
            CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, status TEXT);
            CREATE TABLE IF NOT EXISTS events(id TEXT, status TEXT);
            CREATE INDEX IF NOT EXISTS task_events ON events(id);
        """)
        dispatch.install(db)
        db.execute("BEGIN IMMEDIATE")
        manager.install(db)
        db.execute("CREATE TABLE IF NOT EXISTS results(attempt_id TEXT PRIMARY KEY, pr_number INTEGER, head_sha TEXT)")
        for table in ("tasks", "events"):
            if "attempt" not in {row[1] for row in db.execute(f"PRAGMA table_info({table})")}:
                db.execute(f"ALTER TABLE {table} ADD COLUMN attempt INTEGER NOT NULL DEFAULT 1")


def pick_work(path, owner, providers, revisions, runtime_mode):
    return dispatch.claim_work(path, owner, providers, revisions=revisions, runtime_mode=runtime_mode)

finish_work = dispatch.finish


def create_app(path: str, key: str, provider: Provider = Mock(), *,
               planner=None, projects=None, adapters=None, github=None, owner_key=None, publisher=None,
               runtime_mode="mock", simulator=None, probes=None, direct=None, pilot=None):
    registry = dict(projects or {})
    adapters = dict(adapters or {})
    revisions = {project: manager.policy_revision(policy) for project, policy in registry.items()}
    if len(key) != 64 or any(char not in "0123456789abcdef" for char in key):
        raise ValueError("Expected a 32-byte hex relay key")

    if owner_key is not None and (len(owner_key) != 64 or owner_key == key
                                  or any(char not in "0123456789abcdef" for char in owner_key)):
        raise ValueError("Expected an independent 32-byte hex owner key")

    def require_owner(x_agentrelay_owner_key: str = Header("")):
        if owner_key is None or not secrets.compare_digest(x_agentrelay_owner_key.encode(), owner_key.encode()):
            raise HTTPException(403, "Independent owner authorization required")

    def authorize(authorization: str = Header("")):
        if not secrets.compare_digest(authorization.encode(), f"Bearer {key}".encode()):
            raise HTTPException(401)

    async def execute(app):
        owner = str(uuid4())
        pending = None
        delay = POLL_SECONDS
        while True:
            try:
                if pending is not None:
                    # Hold the outcome while SQLite is unavailable. Never rerun the mock
                    # just because writing its final state failed.
                    finish_work(path, *pending)
                    pending = None
                if simulator is not None:
                    simulator.advance(path)
                row = pick_work(path, owner, tuple(adapters), revisions, runtime_mode)
            except sqlite3.Error as exc:
                if not app.state.worker_db_error:
                    LOG.error("Worker database operation failed (%s); retrying", type(exc).__name__)
                app.state.worker_db_error = True
                await asyncio.sleep(delay)
                delay = min(delay * 2, 2)
                continue
            if app.state.worker_db_error:
                LOG.info("Worker database access recovered")
            app.state.worker_db_error = False
            delay = POLL_SECONDS
            if row is None:
                await asyncio.sleep(POLL_SECONDS)
                continue
            if row.provider:
                spec = owner_actions.decode_spec(row.spec, row.attempt_id)
                reference = None
                fenced = False
                try:
                    async with asyncio.timeout(250), app.state.external_lock:
                        fenced = dispatch.fence(path, row)
                        if not fenced:
                            continue
                        try:
                            validate_spec(spec)
                        except ValueError as exc:
                            raise NotSubmitted("Approved specification needs replacement") from exc
                        if row.provider == "claude":
                            if publisher is None:
                                raise NotSubmitted("No protected specification publisher is configured")
                            try:
                                spec = replace(spec, spec_sha=await publisher.publish(spec))
                                validate_spec(spec, published=True)
                                dispatch.record_spec(path, row, spec)
                            except Exception as exc:
                                # Publishing the immutable document does not open a PR.
                                raise NotSubmitted("Approved specification could not be published") from exc
                        adapter = adapters[row.provider]
                        if isinstance(adapter, (CodexCloud, CodexClient)):
                            reference = await adapter.submit_observed(
                                spec, remember=lambda ref: dispatch.remember_reference(path, row, ref)
                            )
                        else:
                            reference = await adapter.submit(spec)
                        validate_reference(reference)
                except NotSubmitted:
                    pending = (row, "rejected")
                except Exception as exc:
                    # Until fence() returns true no provider call can run. If its
                    # commit was uncertain the lease will expire into unknown.
                    LOG.warning("External attempt %s interrupted (%s)",
                                row.attempt_id, type(exc).__name__)
                    if fenced:
                        pending = (row, "unknown")
                else:
                    pending = (row, "submitted", reference)
                continue
            try:
                async with asyncio.timeout(250):
                    await provider.run(Request(id=row.task_id, project=row.project, prompt=row.prompt))
            except Exception as exc:
                LOG.warning("Mock task %s attempt %s failed (%s)",
                            row.task_id, row.ordinal, type(exc).__name__)
                pending = (row, "failed")
            else:
                pending = (row, "completed")

    @asynccontextmanager
    async def lifespan(app):
        with dispatch.instance_lock(path):
            if probes is not None:
                await probes()
            initialize(path)
            if direct is not None:
                direct.initialize()
            with connect(path) as db:
                db.execute("BEGIN IMMEDIATE")
                dispatch.recover(db, 0, startup=True)
                db.execute("UPDATE follow_ups SET phase='unknown' WHERE phase='submitting'")
            if pilot is not None:
                pilot.initialize()
            app.state.worker_db_error = False
            app.state.planner_lock = asyncio.Lock()
            app.state.external_lock = asyncio.Lock()
            app.state.worker = asyncio.create_task(execute(app))

            def report_failure(worker):
                if not worker.cancelled() and worker.exception() is not None:
                    LOG.error("Worker stopped unexpectedly", exc_info=worker.exception())

            app.state.worker.add_done_callback(report_failure)
            if pilot is not None:
                app.state.pilot_worker = asyncio.create_task(pilot.run())
                app.state.pilot_worker.add_done_callback(report_failure)
            try:
                yield
            finally:
                if pilot is not None:
                    app.state.pilot_worker.cancel()
                    with suppress(asyncio.CancelledError):
                        await app.state.pilot_worker
                if direct is not None:
                    await direct.close()
                app.state.worker.cancel()
                with suppress(asyncio.CancelledError):
                    await app.state.worker

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    owner_routes = APIRouter(dependencies=[Depends(authorize)])

    @app.exception_handler(sqlite3.Error)
    async def database_unavailable(request, exc):
        LOG.warning("Relay database operation failed (%s)", type(exc).__name__)
        return JSONResponse({"detail": "Database unavailable"}, status_code=503)

    @owner_routes.get("/health")
    def health():
        if app.state.worker.done() or app.state.worker_db_error or (pilot and app.state.pilot_worker.done()):
            raise HTTPException(503, "Worker unavailable")
        with connect(path) as db:
            db.execute("SELECT id FROM tasks LIMIT 1").fetchone()
        return {"status": "ok"}

    @app.get("/live", status_code=204)
    def live():
        try:
            health()
        except (HTTPException, sqlite3.Error):
            return Response(status_code=503)
        return Response(status_code=204)

    def admit_work():
        if app.state.worker.done() or app.state.worker_db_error or (pilot and app.state.pilot_worker.done()):
            raise HTTPException(503, "Worker unavailable")

    async def bounded_body(http_request):
        body = bytearray()
        async for chunk in http_request.stream():
            if len(body) + len(chunk) > MAX_BODY_BYTES:
                raise HTTPException(413, "Request body exceeds 64 KiB")
            body.extend(chunk)
        return body

    @owner_routes.post("/requests")
    async def submit(http_request: HttpRequest):
        admit_work()
        try:
            request = Request.model_validate_json(await bounded_body(http_request))
        except ValidationError:
            raise HTTPException(422, "Invalid request ID, project, prompt or JSON") from None
        uid = str(request.id)
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT project,prompt FROM requests WHERE id=?", (uid,)).fetchone()
            if existing is None:
                db.execute("INSERT INTO requests VALUES (?,?,?)", (uid, request.project, request.prompt))
                db.execute("INSERT INTO tasks(id,status,attempt) VALUES (?, 'queued', 1)", (uid,))
                transition(db, uid, 1, "queued")
            elif (existing[0].lower(), existing[1]) != (request.project, request.prompt):
                raise HTTPException(409)
            status, attempt = db.execute("SELECT status,attempt FROM tasks WHERE id=?", (uid,)).fetchone()
        return {"id": uid, "status": status, "attempt": attempt}

    @owner_routes.post("/requests/{request_id}/attempts/{failed_attempt}/retry")
    async def retry(request_id: UUID, failed_attempt: Annotated[int, Path(ge=1, le=2**63-2)]):
        admit_work()
        uid = str(request_id)
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status,attempt FROM tasks WHERE id=?", (uid,)).fetchone()
            if row is None:
                raise HTTPException(404)
            status, attempt = row
            if db.execute("SELECT 1 FROM planned_tasks WHERE task_id=?", (uid,)).fetchone():
                raise HTTPException(409, "External retry requires owner reconciliation")
            if failed_attempt > attempt or (failed_attempt == attempt and status != "failed"):
                raise HTTPException(409)
            if failed_attempt == attempt:
                transition(db, uid, attempt + 1, "queued")
            else:
                status = db.execute("""
                    SELECT status FROM events WHERE id=? AND attempt=? ORDER BY rowid DESC LIMIT 1
                """, (uid, failed_attempt + 1)).fetchone()[0]
            return {"id": uid, "status": "queued" if failed_attempt == attempt else status,
                    "attempt": failed_attempt + 1}

    @owner_routes.get("/requests/{request_id}/events")
    async def events(request_id: UUID, attempt: Annotated[int | None, Query(ge=1, le=2**63-1)] = None,
                     after: Annotated[int, Query(ge=0, le=2**63-1)] = 0):
        uid = str(request_id)
        with connect(path) as db:
            row = db.execute("SELECT attempt FROM tasks WHERE id=?", (uid,)).fetchone()
            if row is None or (attempt is not None and attempt > row[0]):
                raise HTTPException(404)
            selected = attempt if attempt is not None else row[0]
            if after and not db.execute(
                "SELECT 1 FROM events WHERE id=? AND attempt=? AND rowid=?", (uid, selected, after)
            ).fetchone():
                raise HTTPException(400, "Invalid cursor")

        async def stream():
            cursor = after
            loop = asyncio.get_running_loop()
            last_write = loop.time()
            while not app.state.worker.done():
                try:
                    with connect(path) as db:
                        rows = db.execute("""
                            SELECT e.rowid,e.status,a.attempt_id FROM events e
                            LEFT JOIN execution_attempts a ON a.task_id=e.id AND a.ordinal=e.attempt
                            WHERE e.id=? AND e.attempt=? AND e.rowid>=?
                            ORDER BY e.rowid
                        """, (uid, selected, cursor)).fetchall()
                except sqlite3.Error:
                    # EOF prompts a reconnect with the last acknowledged cursor.
                    return
                for position, (event_id, status, attempt_id) in enumerate(rows):
                    if event_id > cursor:
                        cursor = event_id
                        event = {"cursor": cursor, "status": status, "attempt": selected}
                        if attempt_id and status != "queued":
                            event["attempt_id"] = attempt_id
                        yield json.dumps(event) + "\n"
                        last_write = loop.time()
                    if status in TERMINAL and position == len(rows) - 1:
                        return
                if loop.time() - last_write >= HEARTBEAT_SECONDS:
                    yield '{"type":"heartbeat"}\n'
                    last_write = loop.time()
                await asyncio.sleep(POLL_SECONDS)

        return StreamingResponse(stream(), media_type="application/x-ndjson",
                                 headers={"Cache-Control": "no-store"})

    @owner_routes.post("/plans", status_code=201)
    async def propose(http_request: HttpRequest):
        if runtime_mode == "pilot":
            require_owner(http_request.headers.get("X-AgentRelay-Owner-Key", ""))
        if planner is None:
            raise HTTPException(503, "Project manager disabled")
        try:
            body = await bounded_body(http_request)
            incoming = json.loads(body)
            manager.approved_text(incoming["prompt"])
            request = Request.model_validate_json(body)
        except (ValueError, TypeError, KeyError):
            raise HTTPException(422, "Invalid plan request or unsafe text formatting") from None
        policy = registry.get(request.project)
        if policy is None:
            raise HTTPException(403, "Project is outside the configured registry")
        plan_id = str(request.id)
        request_digest = manager.digest(manager.canonical([request.project, request.prompt]))
        with connect(path) as db:
            saved = db.execute("SELECT body,digest,approved,request_digest,runtime_mode FROM plans WHERE id=?",
                               (plan_id,)).fetchone()
        if saved:
            if saved[3] != request_digest or saved[4] != runtime_mode:
                raise HTTPException(409, "Plan request ID already used")
            return {"id": plan_id, "digest": saved[1], "approved": saved[2] == 1, "plan": json.loads(saved[0])}
        if app.state.planner_lock.locked():
            raise HTTPException(429, "Project manager is busy")
        async with app.state.planner_lock:
            try:
                async with asyncio.timeout(250):
                    plan = await planner.propose(request.project, request.prompt, policy)
                manager.validate(plan, request.project, policy)
                plan = plan.model_copy(update={"project": request.project})
            except (CLIError, OSError, TimeoutError, SubmissionUncertain, NotSubmitted):
                raise HTTPException(503, "Project manager unavailable") from None
            except ValueError:
                raise HTTPException(422, "Proposed plan violates policy") from None
            plan_id = str(request.id)
            with connect(path) as db:
                digest = manager.save_plan(db, plan_id, request.project, plan, policy, request_digest, runtime_mode)
        return {"id": plan_id, "digest": digest, "approved": False, "plan": plan.model_dump()}

    @owner_routes.post("/plans/{plan_id}/approve/{digest}", dependencies=[Depends(require_owner)])
    def approve(plan_id: UUID, digest: str):
        plan_id = str(plan_id)
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT project,body,digest,policy_revision,approved FROM plans WHERE id=? AND runtime_mode=?",
                             (plan_id, runtime_mode)).fetchone()
            if row is None:
                raise HTTPException(404)
            project, body, expected, revision, approved = row
            if digest != expected:
                raise HTTPException(409, "Plan digest mismatch")
            if approved < 0:
                raise HTTPException(409, "Plan was rejected")
            if approved:
                return {"tasks": dict(db.execute(
                    "SELECT plan_task,task_id FROM planned_tasks WHERE plan_id=?", (plan_id,)
                ).fetchall())}
            policy = registry.get(project)
            if policy is None or revision != revisions.get(project):
                raise HTTPException(409, "Project policy changed")
            plan = manager.Plan.model_validate_json(body)
            manager.validate(plan, project, policy)
            if github is None or not policy.required_checks or not policy.result_author_ids or any(
                task.agent not in adapters for task in plan.tasks
            ):
                raise HTTPException(503, "A required execution or verification provider is disabled")
            owner_actions.record(db, f"approve:{plan_id}", "approve", plan_id, {"digest": digest})
            return {"tasks": manager.approve_plan(db, plan_id, plan, policy)}

    @owner_routes.post("/plans/{plan_id}/reject/{digest}", dependencies=[Depends(require_owner)])
    def reject(plan_id: UUID, digest: str):
        uid = str(plan_id)
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT digest,approved FROM plans WHERE id=? AND runtime_mode=?", (uid, runtime_mode)).fetchone()
            if row is None:
                raise HTTPException(404)
            if row[0] != digest or row[1] == 1:
                raise HTTPException(409, "Plan changed or was already approved")
            owner_actions.record(db, f"reject:{uid}", "reject", uid, {"digest": digest})
            db.execute("UPDATE plans SET approved=-1 WHERE id=?", (uid,))
        return {"state": "rejected"}

    @owner_routes.get("/plans/{plan_id}")
    def get_plan(plan_id: UUID):
        uid = str(plan_id)
        with connect(path) as db:
            row = db.execute("SELECT body,digest,approved,runtime_mode FROM plans WHERE id=?", (uid,)).fetchone()
            if row is None:
                raise HTTPException(404)
            tasks = db.execute("""
                SELECT p.plan_task,t.id,t.status,t.attempt,a.attempt_id,r.pr_number,r.head_sha
                FROM planned_tasks p JOIN tasks t ON t.id=p.task_id
                LEFT JOIN execution_attempts a ON a.task_id=t.id AND a.ordinal=t.attempt
                LEFT JOIN results r ON r.attempt_id=a.attempt_id WHERE p.plan_id=?
            """, (uid,)).fetchall()
        simulated = row[3] == "simulation"
        if simulated:
            tasks = [(*task[:-2], None, task[-1]) for task in tasks]
        return {"id": uid, "plan": json.loads(row[0]), "digest": row[1], "simulated": simulated,
                "state": {-1: "rejected", 0: "proposed", 1: "approved"}[row[2]],
                "tasks": [dict(zip(("name", "id", "status", "attempt", "attempt_id", "pr", "head_sha"), task))
                          for task in tasks]}

    def load_attempt(task_id, attempt_id):
        with connect(path) as db:
            row = dispatch.get_attempt(db, task_id, attempt_id)
        if row is None:
            raise HTTPException(404)
        ordinal, phase, reference, agent, body = row
        spec = owner_actions.decode_spec(body, attempt_id)
        return ordinal, phase, reference, agent, spec

    def current_policy(db, task_id, project):
        revision = db.execute("""
            SELECT p.policy_revision FROM plans p JOIN planned_tasks t ON t.plan_id=p.id
            WHERE t.task_id=? AND p.runtime_mode=?
        """, (task_id, runtime_mode)).fetchone()
        return revision is not None and revision[0] == revisions.get(project)

    @owner_routes.get("/executions/{task_id}/{attempt_id}")
    def execution(task_id: UUID, attempt_id: UUID):
        _, phase, reference, _, _ = load_attempt(str(task_id), str(attempt_id))
        return {"status": phase, "reference": reference}

    @owner_routes.post("/executions/{task_id}/{attempt_id}/reconcile", dependencies=[Depends(require_owner)])
    async def reconcile(task_id: UUID, attempt_id: UUID):
        task_id, attempt_id = str(task_id), str(attempt_id)
        ordinal, phase, reference, agent, spec = load_attempt(task_id, attempt_id)
        adapter = adapters.get(agent)
        if phase != "unknown":
            return {"status": phase}
        with connect(path) as db:
            if adapter is None or not current_policy(db, task_id, spec.project):
                raise HTTPException(503, "Execution provider disabled or policy changed")
        try:
            async with asyncio.timeout(10):
                recovered = await adapter.reconcile(spec, reference)
                if not isinstance(recovered, Reconciliation):
                    raise ValueError("Incompatible provider reconciliation response")
        except Exception:
            raise HTTPException(503, "Reconciliation unavailable") from None
        if recovered.status is ReconciliationStatus.FOUND:
            with connect(path) as db:
                db.execute("BEGIN IMMEDIATE")
                dispatch.record_reconciled(db, task_id, attempt_id, ordinal, recovered.reference)
        _, phase, reference, _, _ = load_attempt(task_id, attempt_id)
        return {"status": phase, "reference": reference, "reconciliation": recovered.status.value}

    @owner_routes.post("/executions/{task_id}/{attempt_id}/replace/{operation}",
                       dependencies=[Depends(require_owner)])
    async def replace_attempt(task_id: UUID, attempt_id: UUID, operation: UUID, http_request: HttpRequest):
        task_id, attempt_id, operation = str(task_id), str(attempt_id), str(operation)
        try:
            evidence = FollowUp.model_validate_json(await bounded_body(http_request)).prompt
        except ValidationError:
            raise HTTPException(422, "Attested evidence is required") from None
        ordinal, phase, reference, _, spec = load_attempt(task_id, attempt_id)
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                created = owner_actions.record(db, operation, "replace-attempt", attempt_id, {
                    "checked": evidence, "reference": reference.identifier if reference else None,
                })
            except ValueError:
                raise HTTPException(409, "Recovery operation ID already used") from None
            if not created:
                return {"attempt": ordinal + 1}
            current = db.execute("""
                SELECT t.attempt,a.phase FROM tasks t JOIN execution_attempts a
                ON a.task_id=t.id AND a.ordinal=t.attempt WHERE t.id=?
            """, (task_id,)).fetchone()
            if (current not in ((ordinal, "unknown"), (ordinal, "rejected"))
                    or not current_policy(db, task_id, spec.project)):
                raise HTTPException(409, "Only the current unknown or rejected attempt may be replaced")
            db.execute("UPDATE execution_attempts SET phase='abandoned' WHERE attempt_id=?", (attempt_id,))
            owner_actions.update_template(db, spec, ordinal + 1,
                                          result_branch=f"{spec.agent}/agentrelay-{operation}")
        return {"attempt": ordinal + 1}

    @owner_routes.post("/tasks/{task_id}/base/{base_sha}/{operation}", dependencies=[Depends(require_owner)])
    def bind_base(task_id: UUID, base_sha: str, operation: UUID):
        task_id, operation = str(task_id), str(operation)
        with connect(path) as db:
            task = db.execute("""SELECT p.spec,t.status,t.attempt FROM planned_tasks p
                                 JOIN tasks t ON t.id=p.task_id WHERE p.task_id=?""", (task_id,)).fetchone()
            evidence = db.execute("""
                SELECT r.head_sha FROM prerequisites d JOIN execution_attempts a ON a.task_id=d.required_id
                JOIN results r ON r.attempt_id=a.attempt_id WHERE d.task_id=?
            """, (task_id,)).fetchall()
            prior = db.execute("SELECT kind,subject,evidence FROM owner_actions WHERE operation_id=?",
                               (operation,)).fetchone()
        if prior == ("bind-base", task_id, manager.canonical({"base": base_sha})):
            return {"status": "queued", "base_sha": base_sha}
        if task is None:
            raise HTTPException(404)
        spec = owner_actions.decode_spec(task[0])
        if task[1] != "blocked" or not spec.dependencies or len(evidence) != len(spec.dependencies) or not github:
            raise HTTPException(409, "Verified prerequisites and a blocked task are required")
        try:
            verify_dependency_base(github, spec, base_sha, tuple(sha for (sha,) in evidence))
        except (EvidenceError, KeyError, TypeError):
            raise HTTPException(409, "Base does not contain all verified prerequisite heads") from None
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            if (db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone() != ("blocked",)
                    or not current_policy(db, task_id, spec.project)):
                raise HTTPException(409, "Task or policy changed")
            try:
                owner_actions.record(db, operation, "bind-base", task_id, {"base": base_sha})
            except ValueError:
                raise HTTPException(409, "Base operation ID already used") from None
            owner_actions.update_template(db, spec, task[2], base_sha=base_sha)
        return {"status": "queued", "base_sha": base_sha}

    @owner_routes.post("/executions/{task_id}/{attempt_id}/follow-ups/{follow_up_id}", dependencies=[Depends(require_owner)])
    async def follow_up(task_id: UUID, attempt_id: UUID, follow_up_id: UUID, http_request: HttpRequest):
        task_id, attempt_id, follow_up_id = str(task_id), str(attempt_id), str(follow_up_id)
        try:
            request = FollowUp.model_validate_json(await bounded_body(http_request))
        except ValidationError:
            raise HTTPException(422, "Invalid follow-up") from None
        _, phase, reference, agent, spec = load_attempt(task_id, attempt_id)
        adapter = adapters.get(agent)
        fingerprint = manager.digest(request.prompt)
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT attempt_id,digest,phase FROM follow_ups WHERE id=?",
                                  (follow_up_id,)).fetchone()
            if existing is not None:
                if existing[:2] != (attempt_id, fingerprint):
                    raise HTTPException(409, "Follow-up ID already used")
                return {"status": existing[2]}
            if not isinstance(adapter, (CodexCloud, CodexClient)) or phase != "submitted" or reference is None:
                raise HTTPException(409, "A submitted Codex session is required")
            if not current_policy(db, task_id, spec.project):
                raise HTTPException(409, "Project policy changed")
            if app.state.external_lock.locked():
                raise HTTPException(429, "Execution provider is busy")
            if db.execute("""
                SELECT 1 FROM follow_ups WHERE attempt_id=? AND phase IN ('submitting','unknown')
            """, (attempt_id,)).fetchone():
                raise HTTPException(409, "Previous follow-up requires reconciliation")
            db.execute("INSERT INTO follow_ups VALUES (?,?,?,'submitting')",
                       (follow_up_id, attempt_id, fingerprint))
        try:
            async with asyncio.timeout(250), app.state.external_lock:
                await adapter.follow_up(reference, request.prompt)
        except (CLIError, OSError, TimeoutError, SubmissionUncertain, NotSubmitted):
            status = "unknown"
        else:
            status = "sent"
        with connect(path) as db:
            db.execute("UPDATE follow_ups SET phase=? WHERE id=?", (status, follow_up_id))
        return {"status": status}

    @owner_routes.post("/executions/{task_id}/{attempt_id}/verify/{pr_number}", dependencies=[Depends(require_owner)])
    def verify_result(task_id: UUID, attempt_id: UUID, pr_number: Annotated[int, Path(ge=1)]):
        task_id, attempt_id = str(task_id), str(attempt_id)
        ordinal, phase, _, _, spec = load_attempt(task_id, attempt_id)
        policy = registry.get(spec.project)
        if policy is None or github is None or phase not in {"unknown", "submitted", "completed"}:
            raise HTTPException(409, "Execution is not ready for evidence verification")
        with connect(path) as db:
            if not current_policy(db, task_id, spec.project):
                raise HTTPException(409, "Project policy changed")
        try:
            validate_spec(spec, published=spec.agent == "claude")
            sha = verify(github, spec, policy, pr_number)
        except (EvidenceError, ValueError, KeyError, TypeError):
            raise HTTPException(409, "Result did not satisfy GitHub evidence policy") from None
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT pr_number,head_sha FROM results WHERE attempt_id=?",
                                  (attempt_id,)).fetchone()
            if existing is not None and existing != (pr_number, sha):
                raise HTTPException(409, "A different result was already accepted")
            if existing is None:
                current = db.execute("""
                    SELECT t.attempt,a.phase FROM tasks t JOIN execution_attempts a
                    ON a.task_id=t.id AND a.ordinal=t.attempt WHERE t.id=?
                """, (task_id,)).fetchone()
                if current not in ((ordinal, "unknown"), (ordinal, "submitted")):
                    raise HTTPException(409, "The attempt changed during verification")
                if db.execute("SELECT 1 FROM follow_ups WHERE attempt_id=? AND phase='submitting'",
                              (attempt_id,)).fetchone():
                    raise HTTPException(409, "Cloud follow-up is still submitting")
                db.execute("INSERT INTO results VALUES (?,?,?)", (attempt_id, pr_number, sha))
                db.execute("UPDATE execution_attempts SET phase='completed' WHERE attempt_id=?", (attempt_id,))
                transition(db, task_id, ordinal, "completed")
        return {"status": "completed", "head_sha": sha}

    @owner_routes.get("/roles/health", dependencies=[Depends(require_owner)])
    async def roles_health():
        if probes is None:
            raise HTTPException(503, "Role sockets are disabled")
        try:
            return await probes()
        except (OSError, RuntimeError, ValueError, TimeoutError, NotSubmitted, SubmissionUncertain):
            raise HTTPException(503, "Role isolation or socket probe failed") from None

    app.include_router(owner_routes)
    if pilot is not None:
        app.include_router(pilot.routes(authorize, require_owner, bounded_body))
    if direct is not None:
        app.include_router(direct.routes(authorize, require_owner, bounded_body))
    return app


def factory():
    from runtime import options

    path, key, deployment = options()
    return create_app(path, key, **deployment)
