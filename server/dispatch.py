"""SQLite leases and a write-ahead fence for external submissions."""

import fcntl
import json
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from dispatch_contract import ExternalRef

LEASE_SECONDS = 300


@contextmanager
def connect(path):
    with closing(sqlite3.connect(path, timeout=0.1)) as db, db:
        yield db


@contextmanager
def instance_lock(path):
    lock_path = Path(path).resolve().with_name(Path(path).resolve().name + ".lock")
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Another relay owns this database") from None
        yield
    finally:
        os.close(fd)


def transition(db, uid, attempt, status):
    db.execute("UPDATE tasks SET status=?, attempt=? WHERE id=?", (status, attempt, uid))
    db.execute("INSERT INTO events(id,status,attempt) VALUES (?,?,?)", (uid, status, attempt))


def install(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS execution_attempts(
            task_id TEXT NOT NULL, ordinal INTEGER NOT NULL,
            attempt_id TEXT NOT NULL UNIQUE, owner TEXT, expires REAL,
            phase TEXT NOT NULL, reference_kind TEXT, reference_id TEXT, spec TEXT,
            PRIMARY KEY(task_id, ordinal), UNIQUE(reference_kind, reference_id)
        );
        CREATE TABLE IF NOT EXISTS planned_tasks(
            task_id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, plan_task TEXT NOT NULL,
            provider TEXT NOT NULL, spec TEXT NOT NULL,
            UNIQUE(plan_id, plan_task)
        );
        CREATE TABLE IF NOT EXISTS owner_actions(
            operation_id TEXT PRIMARY KEY, kind TEXT NOT NULL, subject TEXT NOT NULL,
            actor TEXT NOT NULL, recorded_at REAL NOT NULL, evidence TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS follow_ups(
            id TEXT PRIMARY KEY, attempt_id TEXT NOT NULL, digest TEXT NOT NULL,
            phase TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS blocking_follow_up ON follow_ups(attempt_id)
            WHERE phase IN ('submitting','unknown');
        CREATE TABLE IF NOT EXISTS prerequisites(
            task_id TEXT NOT NULL, required_id TEXT NOT NULL, PRIMARY KEY(task_id, required_id)
        );
    """)
    if "spec" not in {row[1] for row in db.execute("PRAGMA table_info(execution_attempts)")}:
        db.execute("ALTER TABLE execution_attempts ADD COLUMN spec TEXT")


def recover(db, now, *, startup=False):
    rows = db.execute("""
        SELECT a.task_id,a.ordinal,a.phase
        FROM execution_attempts a
        WHERE a.owner IS NOT NULL AND (a.expires <= ? OR ?)
    """, (now, startup)).fetchall()
    for uid, ordinal, phase in rows:
        # Once fenced, absence of a reference never proves absence of a submission.
        if phase == "submitting":
            db.execute("""
                UPDATE execution_attempts SET phase='unknown',owner=NULL,expires=NULL
                WHERE task_id=? AND ordinal=?
            """, (uid, ordinal))
            transition(db, uid, ordinal, "unknown")
        else:
            db.execute("""
                UPDATE execution_attempts SET owner=NULL,expires=NULL
                WHERE task_id=? AND ordinal=?
            """, (uid, ordinal))
            # Keep the same attempt and running event when reclaiming pre-fence work.


@dataclass(frozen=True)
class Claim:
    task_id: str
    project: str
    prompt: str
    ordinal: int
    attempt_id: str
    owner: str
    provider: str | None
    spec: str | None
    prerequisites: tuple


def claim_work(path, owner, providers=(), *, revisions=None, now=None, runtime_mode="mock"):
    now = time.time() if now is None else now
    owner = f"{owner}:{uuid4()}"
    revisions = {} if revisions is None else revisions
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        recover(db, now)
        row = db.execute("""
            SELECT t.id,r.project,r.prompt,t.attempt,t.status,p.provider,p.spec,a.attempt_id
            FROM tasks t JOIN requests r ON r.id=t.id
            LEFT JOIN planned_tasks p ON p.task_id=t.id
            LEFT JOIN plans plan ON plan.id=p.plan_id
            LEFT JOIN execution_attempts a ON a.task_id=t.id AND a.ordinal=t.attempt
            WHERE t.status IN ('queued','running') AND a.owner IS NULL
            AND (p.provider IS NULL OR (
                p.provider IN (SELECT value FROM json_each(?)) AND plan.approved=1 AND plan.runtime_mode=?
                AND EXISTS (SELECT 1 FROM json_each(?) WHERE key=plan.project AND value=plan.policy_revision)
            ))
            AND NOT EXISTS (
                SELECT 1 FROM prerequisites d JOIN tasks earlier ON earlier.id=d.required_id
                WHERE d.task_id=t.id AND earlier.status<>'completed'
            )
            ORDER BY r.rowid LIMIT 1
        """, (json.dumps(providers), runtime_mode, json.dumps(revisions))).fetchone()
        if row is None:
            return None
        uid, project, prompt, ordinal, status, provider, spec, attempt_id = row
        attempt_id = attempt_id or str(uuid4())
        db.execute("""
            INSERT INTO execution_attempts(task_id,ordinal,attempt_id,owner,expires,phase,spec)
            VALUES (?,?,?,?,?,'claimed',?)
            ON CONFLICT(task_id,ordinal) DO UPDATE SET owner=excluded.owner,expires=excluded.expires
        """, (uid, ordinal, attempt_id, owner, now + LEASE_SECONDS, spec))
        if status == "queued":
            transition(db, uid, ordinal, "running")
        prerequisites = db.execute("""
            SELECT d.required_id,r.pr_number,r.head_sha
            FROM prerequisites d JOIN execution_attempts a ON a.task_id=d.required_id
            JOIN results r ON r.attempt_id=a.attempt_id WHERE d.task_id=? ORDER BY d.required_id
        """, (uid,)).fetchall()
        return Claim(uid, project, prompt, ordinal, attempt_id, owner, provider, spec, tuple(prerequisites))


def fence(path, claim, *, now=None):
    now = time.time() if now is None else now
    with connect(path) as db:
        return db.execute("""
            UPDATE execution_attempts SET phase='submitting' WHERE attempt_id=? AND owner=?
            AND expires>? AND phase='claimed'
        """, (claim.attempt_id, claim.owner, now)).rowcount == 1


def finish(path, claim, status, reference=None, *, now=None):
    now = time.time() if now is None else now
    phases = {"completed": "claimed", "failed": "claimed", "submitted": "submitting",
              "unknown": "submitting", "rejected": "submitting"}
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        # A conflicting external reference proves neither task owns this evidence.
        if reference and db.execute("""
            SELECT 1 FROM execution_attempts
            WHERE reference_kind=? AND reference_id=? AND attempt_id<>?
        """, (reference.kind, reference.identifier, claim.attempt_id)).fetchone():
            status, reference = "unknown", None
        changed = db.execute("""
            UPDATE execution_attempts SET phase=?,owner=NULL,expires=NULL,
                reference_kind=COALESCE(?,reference_kind),reference_id=COALESCE(?,reference_id)
            WHERE attempt_id=? AND owner=? AND expires>? AND phase=?
        """, (status, reference.kind if reference else None, reference.identifier if reference else None,
              claim.attempt_id, claim.owner, now, phases[status])).rowcount
        if changed:
            transition(db, claim.task_id, claim.ordinal, "failed" if status == "rejected" else status)
        return changed == 1


def get_attempt(db, task_id, attempt_id):
    row = db.execute("""
        SELECT a.ordinal,a.phase,a.reference_kind,a.reference_id,p.provider,COALESCE(a.spec,p.spec)
        FROM execution_attempts a JOIN planned_tasks p USING(task_id)
        WHERE a.task_id=? AND a.attempt_id=?
    """, (task_id, attempt_id)).fetchone()
    if row is None:
        return None
    ordinal, phase, kind, identifier, provider, spec = row
    return ordinal, phase, ExternalRef(kind, identifier) if kind else None, provider, spec


def record_reconciled(db, task_id, attempt_id, ordinal, reference):
    if db.execute("""
        SELECT 1 FROM execution_attempts
        WHERE reference_kind=? AND reference_id=? AND attempt_id<>?
    """, (reference.kind, reference.identifier, attempt_id)).fetchone():
        return False
    changed = db.execute("""
        UPDATE execution_attempts SET phase='submitted',reference_kind=?,reference_id=?
        WHERE attempt_id=? AND phase='unknown' AND
        (reference_id IS NULL OR (reference_kind=? AND reference_id=?))
    """, (reference.kind, reference.identifier, attempt_id,
          reference.kind, reference.identifier)).rowcount
    if changed:
        transition(db, task_id, ordinal, "submitted")
    return changed == 1


def remember_reference(path, claim, reference):
    with connect(path) as db:
        changed = db.execute("""
            UPDATE execution_attempts SET reference_kind=?,reference_id=?
            WHERE attempt_id=? AND owner=? AND phase='submitting' AND expires>?
            AND (reference_id IS NULL OR (reference_kind=? AND reference_id=?))
        """, (reference.kind, reference.identifier, claim.attempt_id, claim.owner,
              time.time(), reference.kind, reference.identifier)).rowcount
        if not changed:
            raise RuntimeError("Submission reference could not be recorded by the lease owner")


def record_spec(path, claim, spec):
    from dataclasses import asdict

    with connect(path) as db:
        if db.execute("""
            UPDATE execution_attempts SET spec=?
            WHERE attempt_id=? AND owner=? AND phase='submitting' AND expires>?
        """, (json.dumps(asdict(spec)), claim.attempt_id, claim.owner, time.time())).rowcount != 1:
            raise RuntimeError("Dispatch lease expired before publication was recorded")
