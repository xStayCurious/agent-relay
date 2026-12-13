"""Owner-approved messaging through the provider CLIs."""
import asyncio
import json
import re
from contextlib import suppress
from typing import Literal
from unicodedata import category
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from codex_cli import CLIError, thread_id
from dispatch import connect
from dispatch_contract import NotSubmitted, SubmissionUncertain, safe_approved_text

SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
OPTION = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
CLAUDE_ID = re.compile(r"(?:session_|cse_)[A-Za-z0-9_-]{1,120}")


def session_reference(provider, value):
    if not value:
        return None
    if provider == "codex":
        try:
            return thread_id(value)
        except CLIError as exc:
            raise ValueError("Enter a Codex Cloud thread UUID") from exc
    if "://" in value:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or parsed.netloc != "claude.ai" or not parsed.path.startswith("/code/"):
            raise ValueError("Enter an official Claude Cloud session link")
        value = parsed.path.removeprefix("/code/").rstrip("/")
    if not CLAUDE_ID.fullmatch(value):
        raise ValueError("Enter a Claude Cloud session ID or link")
    return value


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    provider: Literal["codex", "claude"]
    environment: str | None = None
    models: list[str] = Field(default_factory=list, max_length=20)
    sessions: list[str] = Field(default_factory=list, max_length=50)
    routine: str | None = None  # Claude only: a routine configured in the Claude role, used to start new sessions


def load_profiles(path):
    with open(path, "rb") as source:
        data = source.read(64 * 1024 + 1)
    if len(data) > 64 * 1024:
        raise ValueError("Direct profile file exceeds the size limit")
    values = json.loads(data)
    if not isinstance(values, dict) or not 1 <= len(values) <= 25:
        raise ValueError("Direct requires owner-configured profiles")
    profiles = {}
    for name, raw in values.items():
        profile = Profile.model_validate(raw)
        if (not SLUG.fullmatch(name) or not safe_approved_text(profile.name)
                or any(not OPTION.fullmatch(model) for model in profile.models)
                or (profile.provider == "codex" and (not profile.environment or not OPTION.fullmatch(profile.environment)))
                or (profile.routine is not None and (profile.provider != "claude" or not SLUG.fullmatch(profile.routine)))
                or (profile.provider == "claude" and (profile.environment or profile.models
                                                      or not (profile.sessions or profile.routine)))):
            raise ValueError("Invalid direct profile")
        profile.sessions = [session_reference(profile.provider, item) for item in profile.sessions]
        if not all(profile.sessions) or len(profile.sessions) != len(set(profile.sessions)):
            raise ValueError("Invalid direct profile session list")
        profiles[name] = profile
    return profiles


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    profile: str = Field(max_length=40)
    prompt: str = Field(min_length=1, max_length=4000)
    session: str | None = Field(None, max_length=400)
    model: str | None = Field(None, max_length=128)


def clean_text(value):
    return "".join(c for c in value[:16000] if c in "\n\t" or category(c) not in {"Cc", "Cf", "Cs"})


class Direct:
    def __init__(self, path, profiles, clients):
        self.path, self.profiles, self.clients = path, profiles, clients
        self.worker = None
        self.stopping = set()

    def initialize(self):
        from direct_conversations import ensure_tables
        with connect(self.path) as db:
            ensure_tables(db)
            db.execute("""CREATE TABLE IF NOT EXISTS direct_turns(
                id TEXT PRIMARY KEY, request TEXT NOT NULL, status TEXT NOT NULL,
                session TEXT, text TEXT
            )""")
            db.execute("UPDATE direct_turns SET status='unknown' WHERE status='sending'")

    async def close(self):
        if self.worker is not None:
            self.worker.cancel()
            with suppress(asyncio.CancelledError):
                await self.worker

    def snapshot(self, db, uid):
        row = db.execute("SELECT request,status,session,text FROM direct_turns WHERE id=?", (uid,)).fetchone()
        if row is None:
            raise HTTPException(404, "No message with that request ID")
        encoded, status, session, text = row
        data = json.loads(encoded)
        provider = data["provider"]
        return {"id": uid, "profile": data["profile"], "provider": provider, "status": status,
                "session": session, "text": text,
                "url": f"https://claude.ai/code/{session}" if provider == "claude" and session else None}

    def profile_sessions(self, db, name, profile):
        sessions = list(profile.sessions)
        if profile.provider == "codex":
            sessions.extend(row[0] for row in db.execute("""
                SELECT DISTINCT session FROM direct_turns
                WHERE session IS NOT NULL AND json_extract(request,'$.profile')=?
                AND json_extract(request,'$.provider')='codex'
                AND json_extract(request,'$.environment')=?
                ORDER BY rowid DESC LIMIT 50
            """, (name, profile.environment)))
        from direct_conversations import hidden_sessions, imported_sessions, started_sessions
        sessions.extend(imported_sessions(db, name))
        if profile.provider == "claude":
            sessions.extend(started_sessions(db, name))
        hidden = hidden_sessions(db, name)
        return [item for item in dict.fromkeys(sessions) if item not in hidden]

    async def deliver(self, uid, profile, prompt, session, model):
        def remember(reference):
            if session and reference != session:
                raise ValueError("Provider returned another session")
            with connect(self.path) as db:
                db.execute("UPDATE direct_turns SET session=? WHERE id=?", (reference, uid))

        text = None
        try:
            if profile.provider == "claude" and not session:
                outcome = await self.clients["claude"].start(profile.routine, prompt)
            else:
                outcome = await self.clients[profile.provider].send(profile.environment, session, model, prompt, remember)
            status = "queued" if profile.provider == "claude" else "completed"
            text = clean_text(outcome.get("text") or "") or None
            if outcome.get("session"):
                remember(session_reference(profile.provider, outcome["session"]))
        except NotSubmitted:
            status = "rejected"
        except Exception:
            status = "stopped" if uid in self.stopping else "unknown"
        self.stopping.discard(uid)
        with connect(self.path) as db:
            db.execute("UPDATE direct_turns SET status=?,text=? WHERE id=?", (status, text, uid))

    def routes(self, authorize, require_owner, bounded_body):
        router = APIRouter(prefix="/direct", dependencies=[Depends(authorize), Depends(require_owner)])

        @router.get("/profiles")
        def profiles():
            with connect(self.path) as db:
                return {"profiles": [
                    {"id": name, "name": p.name, "provider": p.provider, "environment": p.environment,
                     "models": p.models, "sessions": self.profile_sessions(db, name, p)}
                    for name, p in self.profiles.items()
                ]}

        @router.post("/profiles/{name}/check")
        async def check(name: str):
            profile = self.profiles.get(name)
            if profile is None:
                raise HTTPException(404, "Unknown profile")
            try:
                await self.clients[profile.provider].check()
            except (RuntimeError, OSError, TimeoutError, NotSubmitted, SubmissionUncertain):
                raise HTTPException(503, "Role unavailable or official account login needs attention") from None
            return {"status": "signed_in"}

        @router.get("/messages/{identifier}")
        def status(identifier: UUID):
            with connect(self.path) as db:
                return self.snapshot(db, str(identifier))

        @router.post("/messages", status_code=202)
        async def send(http: Request):
            try:
                body = Message.model_validate_json(await bounded_body(http))
                if not safe_approved_text(body.prompt) or not body.prompt.strip():
                    raise ValueError("Invalid message")
            except (ValidationError, ValueError):
                raise HTTPException(422, "Enter a valid message") from None
            profile = self.profiles.get(body.profile)
            if profile is None:
                raise HTTPException(404, "Unknown profile")
            try:
                session = session_reference(profile.provider, body.session)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            if (profile.provider == "claude" and not session and not profile.routine) or (body.model and (session or body.model not in profile.models)):
                raise HTTPException(422, "This profile cannot send with those session or model settings")
            uid = str(body.id)
            payload = json.dumps({"profile": body.profile, "provider": profile.provider,
                                  "environment": profile.environment, "session": session,
                                  "model": body.model, "prompt": body.prompt}, sort_keys=True)
            with connect(self.path) as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT request FROM direct_turns WHERE id=?", (uid,)).fetchone()
                if row:
                    if row[0] != payload:
                        raise HTTPException(409, "Request ID was used with different data")
                    return self.snapshot(db, uid)
                if session and session not in self.profile_sessions(db, body.profile, profile):
                    raise HTTPException(403, "This conversation must be added to the profile on the Pi")
                if self.worker is not None and not self.worker.done():
                    raise HTTPException(409, "A provider message is already in flight")
                db.execute("INSERT INTO direct_turns VALUES (?,?,'sending',?,NULL)", (uid, payload, session))
                result = self.snapshot(db, uid)
            self.worker = asyncio.create_task(self.deliver(uid, profile, body.prompt, session, body.model))
            return result

        from direct_conversations import conversation_routes
        conversation_routes(router, self, bounded_body)
        return router
