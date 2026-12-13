"""Saved conversations for Direct chat: titles, import, removal, history, stop, Claude session start.

Metadata only. Provider transcripts stay with the provider; AgentRelay keeps the owner's own prompts, the
replies the CLI returned, and local names. Everything here sits behind the same relay and owner keys as the
rest of /direct.
"""
import json
import os
import re
import stat
import urllib.error
import urllib.request
from typing import Literal
from unicodedata import category
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from direct import session_reference
from dispatch import connect
from dispatch_contract import NotSubmitted, SubmissionUncertain

TABLES = """
CREATE TABLE IF NOT EXISTS direct_titles(profile TEXT NOT NULL, session TEXT NOT NULL, title TEXT NOT NULL,
    PRIMARY KEY(profile, session));
CREATE TABLE IF NOT EXISTS direct_imports(profile TEXT NOT NULL, session TEXT NOT NULL, PRIMARY KEY(profile, session));
CREATE TABLE IF NOT EXISTS direct_hidden(profile TEXT NOT NULL, session TEXT NOT NULL, PRIMARY KEY(profile, session));
"""


def ensure_tables(db):
    db.executescript(TABLES)


def plain(value, limit):
    kept = (" " if category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"} else c for c in str(value))
    return " ".join("".join(kept).split())[:limit]


def imported_sessions(db, name):
    return [row[0] for row in db.execute("SELECT session FROM direct_imports WHERE profile=? ORDER BY rowid", (name,))]


def started_sessions(db, name):
    """Claude sessions this relay created through the profile's routine or already messaged on the owner's behalf."""
    return [row[0] for row in db.execute("""SELECT DISTINCT session FROM direct_turns WHERE session IS NOT NULL
                                            AND status='queued' AND json_extract(request,'$.profile')=?""", (name,))]


def hidden_sessions(db, name):
    return {row[0] for row in db.execute("SELECT session FROM direct_hidden WHERE profile=?", (name,))}


class Import(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile: str = Field(max_length=40)
    ref: str = Field(min_length=1, max_length=400)
    title: str | None = Field(None, max_length=80)


class Rename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile: str = Field(max_length=40)
    session: str = Field(max_length=200)
    title: str = Field(min_length=1, max_length=80)


class Remove(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile: str = Field(max_length=40)
    session: str = Field(max_length=200)


async def parse(model, http, bounded_body):
    try:
        return model.model_validate_json(await bounded_body(http))
    except ValidationError:
        raise HTTPException(422, "Invalid request") from None


def conversation_routes(router, direct, bounded_body):
    """Adds the conversation routes to the owner-protected /direct router."""

    def profile_of(name):
        profile = direct.profiles.get(name)
        if profile is None:
            raise HTTPException(404, "Unknown profile")
        return profile

    def view(db, name, profile, session):
        title = db.execute("SELECT title FROM direct_titles WHERE profile=? AND session=?", (name, session)).fetchone()
        last = db.execute("""SELECT status,text FROM direct_turns WHERE session=? AND json_extract(request,'$.profile')=?
                             ORDER BY rowid DESC LIMIT 1""", (session, name)).fetchone()
        return {"profile": name, "profile_name": profile.name, "provider": profile.provider, "session": session,
                "title": title[0] if title else f"{profile.name} · {session[:13]}",
                "last_status": last[0] if last else None,
                "preview": (plain(last[1], 140) if last and last[1] else None),
                "url": f"https://claude.ai/code/{session}" if profile.provider == "claude" else None}

    @router.get("/conversations")
    def conversations():
        rows = []
        with connect(direct.path) as db:
            for name, profile in direct.profiles.items():
                for session in direct.profile_sessions(db, name, profile):
                    recent = db.execute("""SELECT MAX(rowid) FROM direct_turns WHERE session=?
                                           AND json_extract(request,'$.profile')=?""", (session, name)).fetchone()[0] or 0
                    rows.append((recent, view(db, name, profile, session)))
        rows.sort(key=lambda item: -item[0])
        return {"conversations": [item[1] for item in rows],
                "starters": [{"profile": n, "name": p.name, "provider": p.provider, "models": p.models,
                              "can_start": p.provider == "codex" or bool(p.routine)}
                             for n, p in direct.profiles.items()]}

    @router.post("/conversations/import")
    async def import_conversation(http: Request):
        body = await parse(Import, http, bounded_body)
        profile = profile_of(body.profile)
        try:
            ref = body.ref.strip()
            session = session_reference(profile.provider, ref.lower() if profile.provider == "codex" else ref)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        with connect(direct.path) as db:
            db.execute("INSERT OR IGNORE INTO direct_imports VALUES (?,?)", (body.profile, session))
            db.execute("DELETE FROM direct_hidden WHERE profile=? AND session=?", (body.profile, session))
            if body.title and plain(body.title, 80):
                db.execute("INSERT OR REPLACE INTO direct_titles VALUES (?,?,?)", (body.profile, session, plain(body.title, 80)))
            return view(db, body.profile, profile, session)

    @router.post("/conversations/rename")
    async def rename(http: Request):
        body = await parse(Rename, http, bounded_body)
        profile = profile_of(body.profile)
        title = plain(body.title, 80)
        with connect(direct.path) as db:
            if body.session not in direct.profile_sessions(db, body.profile, profile) or not title:
                raise HTTPException(404, "Unknown conversation")
            db.execute("INSERT OR REPLACE INTO direct_titles VALUES (?,?,?)", (body.profile, body.session, title))
            return view(db, body.profile, profile, body.session)

    @router.post("/conversations/remove")
    async def remove(http: Request):
        """Removes it from this list only. The provider's conversation is untouched."""
        body = await parse(Remove, http, bounded_body)
        profile_of(body.profile)
        with connect(direct.path) as db:
            db.execute("INSERT OR IGNORE INTO direct_hidden VALUES (?,?)", (body.profile, body.session))
        return {"status": "removed from this list"}

    @router.get("/conversations/{name}/{session}/turns")
    def turns(name: str, session: str):
        profile = profile_of(name)
        with connect(direct.path) as db:
            if session not in direct.profile_sessions(db, name, profile):
                raise HTTPException(404, "Unknown conversation")
            rows = db.execute("""SELECT id,json_extract(request,'$.prompt'),status,text FROM direct_turns
                                 WHERE session=? AND json_extract(request,'$.profile')=? ORDER BY rowid""",
                              (session, name)).fetchall()
            return {"conversation": view(db, name, profile, session),
                    "turns": [{"id": r[0], "prompt": r[1], "status": r[2], "text": r[3]} for r in rows]}

    @router.post("/messages/{identifier}/stop")
    async def stop(identifier: UUID):
        uid = str(identifier)
        with connect(direct.path) as db:
            row = db.execute("SELECT status,json_extract(request,'$.provider') FROM direct_turns WHERE id=?", (uid,)).fetchone()
        if row is None:
            raise HTTPException(404, "No message with that request ID")
        if row[1] != "codex":
            raise HTTPException(409, "Only Codex Cloud turns can be stopped. Claude messages finish immediately.")
        if row[0] != "sending":
            return {"status": row[0]}
        direct.stopping.add(uid)
        try:
            await direct.clients["codex"].stop()
        except (OSError, TimeoutError, NotSubmitted, SubmissionUncertain, RuntimeError):
            direct.stopping.discard(uid)
            raise HTTPException(503, "Could not reach the Codex role to stop the turn") from None
        return {"status": "stop requested"}


ROUTINE_HOST = "api.anthropic.com"


def fire_routine(routine, prompt, role_uid):
    """Start a Claude Cloud session through a routine's documented API trigger. Runs inside the Claude role.

    The token file must be owned by the role and private to it. 4xx means Claude refused and nothing started;
    a transport failure or 5xx means a session may exist, so it is reported as uncertain and never retried."""
    url, token_file = routine.get("fire_url", ""), routine.get("token_file", "")
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.hostname != ROUTINE_HOST or not parts.path.startswith("/v1/claude_code/routines/")
            or not parts.path.endswith("/fire") or parts.query):
        raise NotSubmitted("Routine URL is not a Claude routine fire endpoint")
    fd = os.open(token_file, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as source:
        meta = os.fstat(source.fileno())
        if not stat.S_ISREG(meta.st_mode) or meta.st_uid != role_uid or meta.st_mode & 0o077 or meta.st_size > 4096:
            raise NotSubmitted("Routine token file must be private to the Claude role")
        token = source.read().decode().strip()
    request = urllib.request.Request(
        url, data=json.dumps({"text": prompt}).encode(), method="POST",
        headers={"Authorization": f"Bearer {token}", "anthropic-beta": "experimental-cc-routine-2026-04-01",
                 "anthropic-version": "2023-06-01", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = json.load(response)
    except urllib.error.HTTPError as exc:
        if 400 <= exc.code < 500:
            raise NotSubmitted("Claude refused the routine call") from None
        raise SubmissionUncertain("Claude routine call failed after sending") from None
    except (OSError, ValueError):
        raise SubmissionUncertain("No confirmed response from Claude") from None
    session = body.get("claude_code_session_id") if isinstance(body, dict) else None
    if not isinstance(session, str) or not re.fullmatch(r"(?:session_|cse_)[A-Za-z0-9_-]{1,120}", session):
        raise SubmissionUncertain("Claude did not return a session")
    return {"session": session}
