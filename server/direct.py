"""Owner-approved messaging through the provider CLIs."""
import asyncio
import json
import re
from contextlib import suppress
from typing import Literal
from unicodedata import category
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from codex_cli import CLIError, DirectProblem, thread_id
from dispatch import connect
from dispatch_contract import NotSubmitted, SubmissionUncertain, safe_approved_text

SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
OPTION = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
CLAUDE_ID = re.compile(r"(?:session_|cse_)[A-Za-z0-9_-]{1,120}")


def session_reference(provider, value):
    if not value:
        return None
    if provider == "codex":
        if "://" in value:
            parsed = urlsplit(value)
            if parsed.scheme != "https" or parsed.netloc != "chatgpt.com" or not parsed.path.startswith("/codex/"):
                raise ValueError("Enter a Codex Cloud thread UUID or ChatGPT Codex link")
            value = parsed.path.rstrip("/").rsplit("/", 1)[-1]
        try:
            return thread_id(value)
        except CLIError as exc:
            raise ValueError("Enter a Codex Cloud thread UUID") from exc
    if value.startswith("claude.ai/code/"):
        value = "https://" + value
    if "://" in value:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or parsed.netloc != "claude.ai" or not parsed.path.startswith("/code/"):
            raise ValueError("Enter an official Claude Cloud session link")
        value = parsed.path.removeprefix("/code/").rstrip("/")
    if not CLAUDE_ID.fullmatch(value):
        raise ValueError("Enter a Claude Cloud session ID or link")
    return value


def environment_reference(value):
    if value is None or not value.strip():
        return None
    value = value.strip()
    if "://" in value:
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or parsed.netloc != "chatgpt.com"
                or not re.fullmatch(r"/codex/(?:settings/)?environments/[^/]+/?", parsed.path)):
            raise ValueError("Paste a saved Codex environment ID or its ChatGPT link")
        value = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    if not OPTION.fullmatch(value):
        raise ValueError("Invalid saved Codex environment ID")
    return value


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    provider: Literal["codex", "claude"]
    environment: str | None = Field(None, max_length=400)
    models: list[str] = Field(default_factory=list, max_length=20)
    sessions: list[str] = Field(default_factory=list, max_length=50)
    instructions: str = Field("", max_length=2000)
    default_model: str | None = Field(None, max_length=128)

    def normalized(self):
        name, instructions = self.name.strip(), self.instructions.strip()
        if not name or not all(safe_approved_text(value) for value in (self.name, self.instructions)):
            raise ValueError("Enter a valid profile name and instructions")
        default_model = (self.default_model or "").strip() or None
        if self.provider == "codex":
            environment = environment_reference(self.environment)
            models = list(dict.fromkeys(model.strip() for model in self.models))
            if any(not OPTION.fullmatch(model) for model in models) or default_model not in [None, *models]:
                raise ValueError("Enter model IDs and choose a default from that list")
        else:
            if (self.environment or "").strip() or self.models or default_model:
                raise ValueError("Claude uses the existing session's model and environment")
            environment, models = None, []
        sessions = list(dict.fromkeys(session_reference(self.provider, item.strip()) for item in self.sessions))
        if not all(sessions):
            raise ValueError("Enter valid conversation identifiers")
        return self.model_copy(update={"name": name, "instructions": instructions, "environment": environment,
                                       "models": models, "default_model": default_model, "sessions": sessions})


class ProfileEdit(Profile):
    id: str = Field(max_length=40)


class ImportSession(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference: str = Field(min_length=1, max_length=400)


def load_profiles(path):
    with open(path, "rb") as source:
        data = source.read(64 * 1024 + 1)
    if len(data) > 64 * 1024:
        raise ValueError("Direct profile file exceeds the size limit")
    values = json.loads(data)
    if not isinstance(values, dict) or len(values) > 25:
        raise ValueError("Invalid direct profile file")
    profiles = {}
    for name, raw in values.items():
        if not SLUG.fullmatch(name):
            raise ValueError("Invalid direct profile ID")
        profiles[name] = Profile.model_validate(raw).normalized()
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


def problem_text(provider, reason):
    if reason == "sign_in":
        command = "codex login --device-auth" if provider == "codex" else "claude auth login"
        return f"Sign in on the Pi under agentrelay-{provider}: {command}"
    return {
        "limits": "The provider reported a usage or rate limit. Check the account before sending again.",
        "session": "The provider could not open this conversation. Confirm the ID and access in the provider app.",
        "model": "The model is unavailable. Edit the profile or use the provider default.",
        "environment": "The saved environment is unavailable. Check access and the ID in Codex Cloud.",
        "access": "The provider denied access. Check the signed-in account and workspace permissions.",
        "policy": "Claude Cloud sessions are disabled for this account or organization. Check the account and workspace policy.",
        "network": "The Claude role could not verify access to Cloud. Check its network connection and journal on the Pi.",
        "role": "The provider role is unavailable or busy. Check its service on the Pi.",
    }.get(reason, "The provider did not confirm delivery. Check the existing conversation before sending again.")


class Direct:
    def __init__(self, path, profiles, clients):
        self.path, self.seed, self.clients = path, profiles, clients
        self.worker = None

    def initialize(self):
        with connect(self.path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS direct_turns(
                id TEXT PRIMARY KEY, request TEXT NOT NULL, status TEXT NOT NULL,
                session TEXT, text TEXT
            )""")
            if "error" not in {row[1] for row in db.execute("PRAGMA table_info(direct_turns)")}:
                db.execute("ALTER TABLE direct_turns ADD COLUMN error TEXT")
            db.execute("UPDATE direct_turns SET status='unknown' WHERE status='sending'")
            db.execute("CREATE TABLE IF NOT EXISTS direct_profiles(id TEXT PRIMARY KEY, profile TEXT NOT NULL)")
            db.executemany("INSERT OR IGNORE INTO direct_profiles VALUES (?,?)",
                           ((name, profile.model_dump_json()) for name, profile in self.seed.items()))

    def profiles(self, db):
        return {name: Profile.model_validate_json(profile) for name, profile in
                db.execute("SELECT id,profile FROM direct_profiles ORDER BY id")
                if json.loads(profile)["provider"] in self.clients}

    def profile(self, db, name):
        profile = self.profiles(db).get(name)
        if profile is None:
            raise HTTPException(404, "Unknown or unavailable profile")
        return profile

    async def close(self):
        if self.worker is not None:
            self.worker.cancel()
            with suppress(asyncio.CancelledError):
                await self.worker

    def snapshot(self, db, uid):
        row = db.execute("SELECT request,status,session,text,error FROM direct_turns WHERE id=?", (uid,)).fetchone()
        if row is None:
            raise HTTPException(404, "No message with that request ID")
        encoded, status, session, text, error = row
        data = json.loads(encoded)
        provider = data["provider"]
        return {"id": uid, "profile": data["profile"], "provider": provider, "status": status,
                "session": session, "text": text, "error": error,
                "url": f"https://claude.ai/code/{session}" if provider == "claude" and session else None}

    def profile_sessions(self, db, name, profile):
        sessions = list(profile.sessions)
        if profile.provider == "codex":
            sessions.extend(row[0] for row in db.execute("""
                SELECT DISTINCT session FROM direct_turns
                WHERE session IS NOT NULL AND json_extract(request,'$.profile')=?
                AND json_extract(request,'$.provider')='codex'
                AND json_extract(request,'$.environment') IS ?
                ORDER BY rowid DESC LIMIT 50
            """, (name, profile.environment)))
        return list(dict.fromkeys(sessions))

    async def deliver(self, uid, profile, prompt, session, model):
        def remember(reference):
            if session and reference != session:
                raise ValueError("Provider returned another session")
            with connect(self.path) as db:
                db.execute("UPDATE direct_turns SET session=? WHERE id=?", (reference, uid))

        text = error = None
        try:
            outcome = await self.clients[profile.provider].send(profile.environment, session, model, prompt, remember)
            status = "queued" if profile.provider == "claude" else "completed"
            text = clean_text(outcome.get("text") or "") or None
            if outcome.get("session"):
                remember(session_reference(profile.provider, outcome["session"]))
        except DirectProblem as exc:
            status = "unknown" if exc.uncertain else "rejected"
            error = problem_text(profile.provider, exc.reason)
        except NotSubmitted:
            status, error = "rejected", problem_text(profile.provider, "role")
        except Exception:
            status, error = "unknown", problem_text(profile.provider, "delivery")
        with connect(self.path) as db:
            db.execute("UPDATE direct_turns SET status=?,text=?,error=? WHERE id=?", (status, text, error, uid))

    def routes(self, authorize, require_owner, bounded_body):
        router = APIRouter(prefix="/direct", dependencies=[Depends(authorize), Depends(require_owner)])

        async def codex_discovery(operation, cursor, **options):
            client = self.clients.get("codex")
            if client is None:
                raise HTTPException(404, "Codex role is unavailable")
            try:
                return await client.discover(operation, cursor=cursor, **options)
            except DirectProblem as exc:
                code = 404 if exc.reason == "session" else 503
                raise HTTPException(code, problem_text("codex", exc.reason)) from None
            except (AttributeError, OSError, ValueError, TimeoutError, RuntimeError, NotSubmitted, SubmissionUncertain):
                raise HTTPException(503, "Codex local discovery is unavailable. Check the role on the Pi.") from None

        async def private_discovery(response: Response):
            response.headers["Cache-Control"] = "no-store"

        @router.get("/discovery/{provider}/conversations", dependencies=[Depends(private_discovery)])
        async def discover_conversations(provider: Literal["codex", "claude"], scope: Literal["cloud", "local"] = "cloud",
                                         q: str = Query("", max_length=120), cursor: str | None = Query(None, max_length=2048)):
            if provider not in self.clients:
                raise HTTPException(404, "Provider role is unavailable")
            if scope == "local":
                if provider != "codex":
                    raise HTTPException(404, "Claude local discovery is unavailable")
                data = await codex_discovery("conversations", cursor, query=q.strip())
                return {"scope": scope, "source": "codex_app_server", "provider_listing": True, **data}
            with connect(self.path) as db:
                sessions = {
                    session for name, profile in self.profiles(db).items() if profile.provider == provider
                    for session in self.profile_sessions(db, name, profile)
                }
            results = sorted(session for session in sessions if q.strip().lower() in session.lower())
            if cursor is not None and not re.fullmatch(r"[0-9]{1,5}", cursor):
                raise HTTPException(422, "Invalid discovery cursor")
            start = int(cursor or 0)
            return {"scope": scope, "source": "relay", "provider_listing": False,
                    "conversations": [{"id": session, "title": None, "repository": None, "model": None, "updated_at": None}
                                      for session in results[start:start + 50]],
                    "next_cursor": str(start + 50) if start + 50 < len(results) else None}

        @router.get("/discovery/codex/local/{identifier}/history", dependencies=[Depends(private_discovery)])
        async def local_history(identifier: UUID, cursor: str | None = Query(None, max_length=2048)):
            data = await codex_discovery("history", cursor, thread=str(identifier))
            return {"scope": "local", **data}

        @router.get("/discovery/codex/models", dependencies=[Depends(private_discovery)])
        async def discover_models(cursor: str | None = Query(None, max_length=2048)):
            data = await codex_discovery("models", cursor)
            return {"scope": "local", "source": "codex_app_server", "cloud_availability_verified": False, **data}

        @router.get("/profiles")
        def profiles():
            with connect(self.path) as db:
                return {"providers": list(self.clients), "profiles": [
                    {"id": name, **p.model_dump(), "sessions": self.profile_sessions(db, name, p)}
                    for name, p in self.profiles(db).items()
                ]}

        @router.post("/profiles")
        async def save(http: Request):
            try:
                edit = ProfileEdit.model_validate_json(await bounded_body(http))
                if not SLUG.fullmatch(edit.id):
                    raise ValueError("Invalid profile identifier")
                profile = Profile.model_validate(edit.model_dump(exclude={"id"})).normalized()
            except ValueError as exc:
                raise HTTPException(422, str(exc) if type(exc) is ValueError else "Invalid profile") from None
            if profile.provider not in self.clients:
                raise HTTPException(422, "This provider role is not enabled on the Pi")
            with connect(self.path) as db:
                db.execute("BEGIN IMMEDIATE")
                existing = db.execute("SELECT profile FROM direct_profiles WHERE id=?", (edit.id,)).fetchone()
                if existing:
                    old = Profile.model_validate_json(existing[0])
                    if old.provider != profile.provider:
                        raise HTTPException(409, "Create a separate profile for a different provider")
                    profile.sessions = old.sessions
                elif db.execute("SELECT count(*) FROM direct_profiles").fetchone()[0] >= 25:
                    raise HTTPException(409, "Profile limit reached")
                db.execute("""
                    INSERT INTO direct_profiles VALUES (?,?)
                    ON CONFLICT(id) DO UPDATE SET profile=excluded.profile
                """, (edit.id, profile.model_dump_json()))
            return {"id": edit.id}

        @router.post("/profiles/{name}/sessions")
        async def import_session(name: str, http: Request):
            try:
                imported = ImportSession.model_validate_json(await bounded_body(http))
                with connect(self.path) as db:
                    db.execute("BEGIN IMMEDIATE")
                    profile = self.profile(db, name)
                    session = session_reference(profile.provider, imported.reference.strip())
                    if not session:
                        raise ValueError("Enter a conversation ID or link")
                    if session not in profile.sessions:
                        if len(profile.sessions) == 50:
                            raise ValueError("Imported conversation limit reached")
                        profile.sessions.append(session)
                        db.execute("UPDATE direct_profiles SET profile=? WHERE id=?",
                                   (profile.model_dump_json(), name))
            except ValueError as exc:
                raise HTTPException(422, str(exc) if type(exc) is ValueError else "Invalid conversation") from None
            return {"session": session}

        @router.post("/profiles/{name}/check")
        async def check(name: str):
            with connect(self.path) as db:
                profile = self.profile(db, name)
            try:
                await self.clients[profile.provider].check()
            except DirectProblem as exc:
                raise HTTPException(503, problem_text(profile.provider, exc.reason)) from None
            except (RuntimeError, OSError, TimeoutError, NotSubmitted, SubmissionUncertain):
                raise HTTPException(503, problem_text(profile.provider, "role")) from None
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
            with connect(self.path) as db:
                profile = self.profile(db, body.profile)
            try:
                session = session_reference(profile.provider, body.session)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            if not session and profile.provider == "claude":
                raise HTTPException(422, "Import an existing Claude conversation")
            if body.model and (session or body.model not in profile.models):
                raise HTTPException(422, "Choose a configured model for a new Codex conversation")
            model = None if session else body.model or profile.default_model
            prompt = f"{profile.instructions}\n\nUser message:\n{body.prompt}" if profile.instructions else body.prompt
            if len(prompt) > 4000:
                raise HTTPException(422, "Shorten the message or profile instructions")
            uid = str(body.id)
            payload = json.dumps({"profile": body.profile, "provider": profile.provider,
                                  "environment": profile.environment, "session": session,
                                  "model": model, "prompt": prompt}, sort_keys=True)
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
                db.execute("INSERT INTO direct_turns(id,request,status,session) VALUES (?,?,'sending',?)", (uid, payload, session))
                result = self.snapshot(db, uid)
            self.worker = asyncio.create_task(self.deliver(uid, profile, prompt, session, model))
            return result

        return router
