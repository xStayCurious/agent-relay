import asyncio
import json
import os
import re
import secrets
import sqlite3
from contextlib import asynccontextmanager, closing, suppress
from typing import Annotated, Protocol
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, StringConstraints


class Request(BaseModel):
    id: UUID
    project: Annotated[str, StringConstraints(pattern=r"^[\w.-]{1,100}/[\w.-]{1,100}$")]
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class Provider(Protocol):
    async def run(self, request: Request) -> None: ...


class Mock:
    async def run(self, request: Request) -> None:
        await asyncio.sleep(0.6)


def create_app(path: str, key: str, provider: Provider = Mock()):
    if not re.fullmatch("[0-9a-f]{64}", key):
        raise ValueError("Expected a 32-byte hex relay key")

    def authorize(authorization: str = Header("")):
        if not secrets.compare_digest(authorization.encode(), f"Bearer {key}".encode()):
            raise HTTPException(401)

    def update(uid, state):
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE tasks SET status=? WHERE id=?", (state, uid))
            db.execute("INSERT INTO events VALUES (?,?)", (uid, state))

    async def execute(queue):
        while True:
            request = await queue.get()
            uid = str(request.id)
            update(uid, "running")
            try:
                await provider.run(request)
            except Exception:
                update(uid, "failed")
            else:
                update(uid, "completed")

    @asynccontextmanager
    async def lifespan(app):
        queue = app.state.queue = asyncio.Queue()
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY, project TEXT, prompt TEXT);
                CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, status TEXT);
                CREATE TABLE IF NOT EXISTS events(id TEXT, status TEXT);
                CREATE INDEX IF NOT EXISTS task_events ON events(id);
            """)
            # Only the side-effect-free mock can safely restart interrupted work.
            for row in db.execute("""SELECT id,project,prompt FROM requests JOIN tasks USING(id)
                                     WHERE status IN ('queued','running')"""):
                queue.put_nowait(Request(id=row[0], project=row[1], prompt=row[2]))
        worker = asyncio.create_task(execute(queue))
        try:
            yield
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker

    app = FastAPI(lifespan=lifespan, dependencies=[Depends(authorize)],
                  docs_url=None, redoc_url=None, openapi_url=None)

    @app.post("/requests")
    async def submit(request: Request):
        uid = str(request.id)
        with closing(sqlite3.connect(path)) as db, db:
            inserted = db.execute("INSERT OR IGNORE INTO requests VALUES (?,?,?)",
                                  (uid, request.project, request.prompt)).rowcount
            if inserted:
                db.execute("INSERT INTO tasks VALUES (?, 'queued')", (uid,))
                db.execute("INSERT INTO events VALUES (?, 'queued')", (uid,))
            elif db.execute("SELECT project,prompt FROM requests WHERE id=?", (uid,)).fetchone() != (
                request.project, request.prompt
            ):
                raise HTTPException(409)
            status = db.execute("SELECT status FROM tasks WHERE id=?", (uid,)).fetchone()[0]
        if inserted:
            app.state.queue.put_nowait(request)
        return {"id": uid, "status": status}

    @app.get("/requests/{request_id}/events")
    async def events(request_id: UUID):
        uid = str(request_id)
        with closing(sqlite3.connect(path)) as db:
            if not db.execute("SELECT 1 FROM tasks WHERE id=?", (uid,)).fetchone():
                raise HTTPException(404)

        async def stream():
            cursor = 0
            while True:
                with closing(sqlite3.connect(path)) as db:
                    rows = db.execute("SELECT rowid,status FROM events WHERE id=? AND rowid>? ORDER BY rowid",
                                      (uid, cursor)).fetchall()
                for cursor, status in rows:
                    yield json.dumps({"status": status}) + "\n"
                    if status in ("completed", "failed"):
                        return
                await asyncio.sleep(0.1)

        return StreamingResponse(stream(), media_type="application/x-ndjson")

    return app


def factory():
    return create_app(os.getenv("RELAY_DB", "relay.db"), os.environ["RELAY_KEY"])
