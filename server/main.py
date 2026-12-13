import asyncio
import json
import logging
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager, closing, contextmanager, suppress
from typing import Annotated, Protocol
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request as HttpRequest
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, StringConstraints, ValidationError, field_validator

from projects import canonical_project

LOG = logging.getLogger("uvicorn.error")
TERMINAL = {"completed", "failed"}
HEARTBEAT_SECONDS = 5
POLL_SECONDS = 0.1
MAX_BODY_BYTES = 64 * 1024


class Request(BaseModel):
    id: UUID
    project: str
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]

    _project = field_validator("project")(canonical_project)


class Provider(Protocol):
    async def run(self, request: Request) -> None: ...


class Mock:
    async def run(self, request: Request) -> None:
        await asyncio.sleep(0.6)


@contextmanager
def connect(path):
    with closing(sqlite3.connect(path, timeout=0.1)) as db, db:
        yield db


def initialize(path):
    with connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY, project TEXT, prompt TEXT);
            CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, status TEXT);
            CREATE TABLE IF NOT EXISTS events(id TEXT, status TEXT);
            CREATE INDEX IF NOT EXISTS task_events ON events(id);
        """)
        db.execute("BEGIN IMMEDIATE")
        for table in ("tasks", "events"):
            if "attempt" not in {row[1] for row in db.execute(f"PRAGMA table_info({table})")}:
                db.execute(f"ALTER TABLE {table} ADD COLUMN attempt INTEGER NOT NULL DEFAULT 1")


def transition(db, uid, attempt, status):
    db.execute("UPDATE tasks SET status=?, attempt=? WHERE id=?", (status, attempt, uid))
    db.execute("INSERT INTO events(id,status,attempt) VALUES (?,?,?)", (uid, status, attempt))


def pick_work(path):
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""
            SELECT id, project, prompt, attempt, status FROM tasks JOIN requests USING(id)
            WHERE status IN ('queued','running') ORDER BY requests.rowid LIMIT 1
        """).fetchone()
        if row and row[4] == "queued":
            transition(db, row[0], row[3], "running")
        return row


def finish_work(path, uid, attempt, status):
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT attempt,status FROM tasks WHERE id=?", (uid,)).fetchone() == (
            attempt, "running"
        ):
            transition(db, uid, attempt, status)


def create_app(path: str, key: str, provider: Provider = Mock()):
    if len(key) != 64 or any(char not in "0123456789abcdef" for char in key):
        raise ValueError("Expected a 32-byte hex relay key")

    def authorize(authorization: str = Header("")):
        if not secrets.compare_digest(authorization.encode(), f"Bearer {key}".encode()):
            raise HTTPException(401)

    async def execute(app):
        pending = None
        delay = POLL_SECONDS
        while True:
            try:
                if pending is not None:
                    # Hold the outcome while SQLite is unavailable. Never rerun the mock
                    # just because writing its final state failed.
                    finish_work(path, *pending)
                    pending = None
                row = pick_work(path)
            except sqlite3.Error as exc:
                if not app.state.worker_db_error:
                    LOG.error("Mock worker database operation failed (%s); retrying", type(exc).__name__)
                app.state.worker_db_error = True
                await asyncio.sleep(delay)
                delay = min(delay * 2, 2)
                continue
            if app.state.worker_db_error:
                LOG.info("Mock worker database access recovered")
            app.state.worker_db_error = False
            delay = POLL_SECONDS
            if row is None:
                await asyncio.sleep(POLL_SECONDS)
                continue
            uid, project, prompt, attempt, _ = row
            try:
                await provider.run(Request(id=uid, project=project, prompt=prompt))
            except Exception as exc:
                LOG.warning("Mock task %s attempt %s failed (%s)", uid, attempt, type(exc).__name__)
                pending = (uid, attempt, "failed")
            else:
                pending = (uid, attempt, "completed")

    @asynccontextmanager
    async def lifespan(app):
        initialize(path)
        app.state.worker_db_error = False
        app.state.worker = asyncio.create_task(execute(app))

        def report_failure(worker):
            if not worker.cancelled() and worker.exception() is not None:
                LOG.error("Mock worker stopped unexpectedly", exc_info=worker.exception())

        app.state.worker.add_done_callback(report_failure)
        try:
            yield
        finally:
            app.state.worker.cancel()
            with suppress(asyncio.CancelledError):
                await app.state.worker

    app = FastAPI(lifespan=lifespan, dependencies=[Depends(authorize)],
                  docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(sqlite3.Error)
    async def database_unavailable(request, exc):
        LOG.warning("Relay database operation failed (%s)", type(exc).__name__)
        return JSONResponse({"detail": "Database unavailable"}, status_code=503)

    @app.get("/health")
    def health():
        if app.state.worker.done() or app.state.worker_db_error:
            raise HTTPException(503, "Mock worker unavailable")
        with connect(path) as db:
            db.execute("SELECT id FROM tasks LIMIT 1").fetchone()
        return {"status": "ok"}

    def admit_work():
        if app.state.worker.done() or app.state.worker_db_error:
            raise HTTPException(503, "Mock worker unavailable")

    @app.post("/requests")
    async def submit(http_request: HttpRequest):
        admit_work()
        body = bytearray()
        async for chunk in http_request.stream():
            if len(body) + len(chunk) > MAX_BODY_BYTES:
                raise HTTPException(413, "Request body exceeds 64 KiB")
            body.extend(chunk)
        try:
            request = Request.model_validate_json(body)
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

    @app.post("/requests/{request_id}/attempts/{failed_attempt}/retry")
    async def retry(request_id: UUID, failed_attempt: Annotated[int, Path(ge=1, le=2**63-2)]):
        admit_work()
        uid = str(request_id)
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status,attempt FROM tasks WHERE id=?", (uid,)).fetchone()
            if row is None:
                raise HTTPException(404)
            status, attempt = row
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

    @app.get("/requests/{request_id}/events")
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
                            SELECT rowid,status FROM events WHERE id=? AND attempt=? AND rowid>=?
                            ORDER BY rowid
                        """, (uid, selected, cursor)).fetchall()
                except sqlite3.Error:
                    # EOF prompts a reconnect with the last acknowledged cursor.
                    return
                for event_id, status in rows:
                    if event_id > cursor:
                        cursor = event_id
                        yield json.dumps({"cursor": cursor, "status": status, "attempt": selected}) + "\n"
                        last_write = loop.time()
                    if status in TERMINAL:
                        return
                if loop.time() - last_write >= HEARTBEAT_SECONDS:
                    yield '{"type":"heartbeat"}\n'
                    last_write = loop.time()
                await asyncio.sleep(POLL_SECONDS)

        return StreamingResponse(stream(), media_type="application/x-ndjson",
                                 headers={"Cache-Control": "no-store"})

    return app


def factory():
    return create_app(os.getenv("RELAY_DB", "relay.db"), os.environ["RELAY_KEY"])
