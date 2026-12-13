"""Live agent gateway: talk to real Codex Cloud and Claude Cloud through their official tools.

Prototype scope. One small FastAPI app that runs on the Pi as the user who completed the official
sign-in (`codex login --device-auth`, `claude auth login`). It holds no provider credential itself:
the CLIs keep their own login. The only secret it reads is an optional Claude routine token file.

Codex:  `codex exec --cloud [--env ID] [-m MODEL]` for a new thread and `codex exec --cloud resume UUID`
        for an existing one. The agent's replies are streamed back from the CLI's JSON events.
Claude: a new session is started through a routine's documented API trigger. Follow-ups use the
        official `claude -p ... --cloud <session>`. Claude offers no way to read replies back, so the
        app shows a link to the session instead of inventing a transcript.
"""

import asyncio
import json
import os
import re
import secrets
import signal
import sqlite3
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

MAX_TEXT = 20000
MAX_AGENT_TEXT = 200_000
RUN_TIMEOUT = 45 * 60
CLAUDE_ID = re.compile(r"(?:session|cse)_[A-Za-z0-9]{8,120}")
UUID_TEXT = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}")
ENV_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
BIDI = "‪‫‬‭‮⁦⁧⁨⁩​"
SCHEMA = """
CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY, provider TEXT NOT NULL, title TEXT NOT NULL,
  ref TEXT, environment TEXT, model TEXT, routine TEXT, state TEXT NOT NULL DEFAULT 'ok',
  created REAL NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT NOT NULL, kind TEXT NOT NULL,
  text TEXT NOT NULL, ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS events_chat ON events(chat_id, id);
CREATE TABLE IF NOT EXISTS sends(id TEXT PRIMARY KEY, chat_id TEXT NOT NULL);
"""


class Reject(ValueError):
    pass


def parse_claude_ref(text):
    """A bare session_/cse_ ID or claude.ai/code/<id>: the forms Anthropic documents."""
    text = (text or "").strip()
    if CLAUDE_ID.fullmatch(text):
        return text
    try:
        parts = urlsplit(text if "://" in text else "https://" + text)
        port = parts.port
    except ValueError:
        raise Reject("Not a Claude session ID or claude.ai/code URL") from None
    segments = [s for s in parts.path.split("/") if s]
    if (("://" in text and parts.scheme != "https") or parts.hostname != "claude.ai" or port is not None
            or parts.username or parts.password or len(segments) != 2 or segments[0] != "code"
            or not CLAUDE_ID.fullmatch(segments[1])):
        raise Reject("Not a Claude session ID or claude.ai/code URL")
    return segments[1]


def parse_codex_ref(text):
    text = (text or "").strip()
    if not UUID_TEXT.fullmatch(text):
        raise Reject("Paste the Codex thread UUID (the cloud CLI resumes by thread ID only)")
    return str(uuid.UUID(text))


def clean(value, limit):
    """Plain single-line text: control and bidirectional characters become spaces."""
    return " ".join("".join(" " if (ord(c) < 32 or 0x7F <= ord(c) < 0xA0 or c in BIDI) else c
                            for c in str(value)).split())[:limit]


def load_config(path=None):
    path = path or os.environ.get("AGENTRELAY_LIVE_CONFIG", "/etc/agentrelay/live.json")
    config = json.loads(Path(path).read_text())
    key = config.get("relay_key") or Path(config["relay_key_file"]).read_text().strip()
    if not re.fullmatch("[0-9a-f]{64}", key):
        raise ValueError("relay key must be 64 hex characters")
    config["relay_key"] = key
    return config


def fire(routine, text):
    """Start a Claude Cloud session through a routine's documented API trigger."""
    token = Path(routine["token_file"]).read_text().strip()
    url = routine["fire_url"]
    if urlsplit(url).scheme != "https" or urlsplit(url).hostname != "api.anthropic.com":
        raise Reject("Routine URL must be https://api.anthropic.com/...")
    request = urllib.request.Request(
        url, data=json.dumps({"text": text}).encode(), method="POST",
        headers={"Authorization": f"Bearer {token}", "anthropic-beta": "experimental-cc-routine-2026-04-01",
                 "anthropic-version": "2023-06-01", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = json.load(response)
    except urllib.error.HTTPError as exc:
        raise Reject(f"Claude rejected the routine call (HTTP {exc.code}). Nothing was started.") from None
    except (OSError, ValueError):
        raise Reject("No confirmed response from Claude. A session may or may not have started; "
                     "check claude.ai/code before sending again.") from None
    session = body.get("claude_code_session_id", "")
    if not CLAUDE_ID.fullmatch(session):
        raise Reject("Claude replied without a session ID. Check claude.ai/code before sending again.")
    return {"session": session, "url": body.get("claude_code_session_url") or f"https://claude.ai/code/{session}"}


class Gateway:
    def __init__(self, config):
        self.config = config
        self.db_path = config.get("db", "live.db")
        self.q("PRAGMA journal_mode=WAL")
        for statement in SCHEMA.strip().split(";"):
            if statement.strip():
                self.q(statement, write=True)
        self.runs = {}  # chat id -> process (or None while starting)
        self.status_cache = (0.0, None)

    def q(self, sql, args=(), one=False, write=False):
        db = sqlite3.connect(self.db_path, timeout=5)
        try:
            cur = db.execute(sql, args)
            rows = cur.fetchone() if one else cur.fetchall()
            if write:
                db.commit()
            return rows
        finally:
            db.close()

    def event(self, chat_id, kind, text):
        self.q("INSERT INTO events(chat_id,kind,text,ts) VALUES (?,?,?,?)", (chat_id, kind, str(text)[:MAX_TEXT], time.time()), write=True)
        self.q("UPDATE chats SET updated=? WHERE id=?", (time.time(), chat_id), write=True)

    def chat(self, chat_id):
        row = self.q("SELECT id,provider,title,ref,environment,model,routine,state,created,updated FROM chats WHERE id=?",
                     (chat_id,), one=True)
        if row is None:
            raise HTTPException(404, "Unknown chat")
        keys = ("id", "provider", "title", "ref", "environment", "model", "routine", "state", "created", "updated")
        view = dict(zip(keys, row))
        view["running"] = chat_id in self.runs
        if view["provider"] == "claude" and view["ref"]:
            view["url"] = f"https://claude.ai/code/{view['ref']}"
        return view

    def child_env(self, section):
        """The official CLIs get a minimal environment: no API keys and no relay key."""
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8",
               "HOME": section.get("home") or self.config.get("home") or os.environ.get("HOME", "/")}
        for key in ("CODEX_HOME", "CLAUDE_CONFIG_DIR"):
            if section.get(key.lower()):
                env[key] = section[key.lower()]
        return env

    async def capture(self, argv, env, timeout=20, stdin=None):
        proc = await asyncio.create_subprocess_exec(
            *argv, env=env, stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        try:
            out, _ = await asyncio.wait_for(proc.communicate(stdin.encode() if stdin is not None else None), timeout)
        except (asyncio.TimeoutError, OSError):
            proc.kill()
            return None, "timed out"
        return proc.returncode, out.decode("utf-8", "replace")

    async def status(self):
        now = time.monotonic()
        if self.status_cache[1] is not None and now - self.status_cache[0] < 15:
            return self.status_cache[1]
        result = {}
        codex = self.config.get("codex")
        if codex:
            code, out = await self.capture([codex["binary"], "-c", 'cli_auth_credentials_store="file"', "login", "status"],
                                           self.child_env(codex))
            result["codex"] = {
                "configured": True, "logged_in": code == 0 and "Logged in using ChatGPT" in (out or ""),
                "detail": clean(out or "", 160), "environments": sorted(codex.get("environments", {})),
                "effort_supported": False,
                "effort_note": "The Codex Cloud CLI cannot set a reasoning effort. The environment default applies.",
                "model_note": "A model can be named for a new conversation. Resumed threads keep their model."}
        claude = self.config.get("claude")
        if claude:
            code, out = await self.capture([claude["binary"], "auth", "status"], self.child_env(claude))
            logged = False
            try:
                logged = bool(json.loads(out)["loggedIn"])
            except (ValueError, KeyError, TypeError):
                pass
            result["claude"] = {
                "configured": True, "logged_in": logged, "detail": "" if logged else clean(out or "", 160),
                "routines": sorted(claude.get("routines", {})), "can_start_sessions": bool(claude.get("routines")),
                "can_follow_up": logged,
                "reply_note": "Claude replies stay in the Claude app. AgentRelay can send messages but cannot read replies."}
        self.status_cache = (now, result)
        return result

    async def send(self, chat, text):
        cid = chat["id"]
        self.event(cid, "user", text)
        try:
            if chat["provider"] == "codex":
                await self.run_codex(chat, text)
            else:
                await self.run_claude(chat, text)
        except asyncio.CancelledError:
            self.event(cid, "error", "Stopped. The cloud task may still be running. Check before sending again.")
            raise
        except Exception as exc:  # report every failure; never claim success
            self.event(cid, "error", f"Unexpected relay error: {type(exc).__name__}")
        finally:
            self.runs.pop(cid, None)
            self.event(cid, "end", "")

    def kill(self, proc, sig=signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            pass

    async def run_codex(self, chat, text):
        cfg = self.config["codex"]
        cid = chat["id"]
        base = [cfg["binary"], "exec", "-c", 'cli_auth_credentials_store="file"', "--cloud"]
        if chat["ref"]:
            argv = base + ["--skip-git-repo-check", "--json", "resume", chat["ref"], "-"]
        else:
            environments = cfg.get("environments", {})
            if (chat["environment"] or "") not in environments:
                self.event(cid, "error", "Choose a configured Codex environment for a new conversation.")
                return
            env_id = environments[chat["environment"]]  # null: the account's default environment
            if env_id is not None and not ENV_ID.fullmatch(str(env_id)):
                self.event(cid, "error", "Invalid environment identifier in the relay configuration.")
                return
            argv = base + (["--env", env_id] if env_id else [])
            if chat["model"]:
                if not MODEL.fullmatch(chat["model"]):
                    self.event(cid, "error", "Invalid model identifier")
                    return
                argv += ["-m", chat["model"]]
            argv += ["--skip-git-repo-check", "--json", "-"]
        self.event(cid, "status", "Sending to Codex Cloud...")
        proc = await asyncio.create_subprocess_exec(
            *argv, env=self.child_env(cfg), cwd=cfg.get("cwd", "/"), start_new_session=True,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        self.runs[cid] = proc
        done = failed = False
        budget = MAX_AGENT_TEXT
        stderr_task = asyncio.create_task(proc.stderr.read(8192))
        try:
            proc.stdin.write(text.encode())
            await proc.stdin.drain()
            proc.stdin.close()
            async with asyncio.timeout(RUN_TIMEOUT):
                async for line in proc.stdout:
                    try:
                        ev = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(ev, dict):
                        continue
                    kind = ev.get("type")
                    item = ev.get("item") if isinstance(ev.get("item"), dict) else {}
                    if kind == "thread.started" and UUID_TEXT.fullmatch(str(ev.get("thread_id", ""))):
                        self.q("UPDATE chats SET ref=? WHERE id=? AND ref IS NULL", (ev["thread_id"], cid), write=True)
                        self.event(cid, "thread", ev["thread_id"])
                    elif kind == "item.completed" and item.get("type") == "agent_message":
                        budget -= len(str(item.get("text", "")))
                        if budget > 0:
                            self.event(cid, "agent", item.get("text", ""))
                    elif kind == "item.started" and item.get("type") in {"command_execution", "file_change", "web_search", "mcp_tool_call"}:
                        label = item["type"].replace("_", " ")
                        self.event(cid, "status", label + (": " + clean(item["command"], 120) if item.get("command") else ""))
                    elif kind == "turn.completed":
                        done = True
                    elif kind in {"turn.failed", "error"}:
                        failed = True
                        detail = ev.get("error") if isinstance(ev.get("error"), dict) else ev
                        self.event(cid, "error", clean(detail.get("message", "Codex reported an error"), 400))
                await proc.wait()
        except TimeoutError:
            self.kill(proc)
            self.event(cid, "error", "Timed out waiting for Codex. The cloud task may still be running.")
            return
        finally:
            if proc.returncode is None:
                self.kill(proc)
        err = clean((await stderr_task).decode("utf-8", "replace"), 400)
        if failed:
            return
        if done and proc.returncode == 0:
            self.event(cid, "done", "Codex finished this turn.")
        else:
            self.event(cid, "error", f"Codex ended without completing (exit {proc.returncode}). {err}".strip())

    async def run_claude(self, chat, text):
        cfg = self.config["claude"]
        cid = chat["id"]
        if not chat["ref"]:
            routine = cfg.get("routines", {}).get(chat["routine"] or "")
            if not routine:
                self.event(cid, "error", "Choose a configured Claude routine to start a new session.")
                return
            self.event(cid, "status", "Starting a Claude Cloud session...")
            try:
                data = await asyncio.to_thread(fire, routine, text)
            except Reject as exc:
                self.event(cid, "error", str(exc))
                return
            self.q("UPDATE chats SET ref=? WHERE id=? AND ref IS NULL", (data["session"], cid), write=True)
            self.event(cid, "thread", data["session"])
            self.event(cid, "link", data["url"])
            self.event(cid, "done", "Session started in Claude Cloud. Open it to follow the work.")
            return
        self.event(cid, "status", "Sending to the Claude Cloud session...")
        code, out = await self.capture([cfg["binary"], "-p", "--cloud", chat["ref"], "--output-format", "json"],
                                       self.child_env(cfg), 60, stdin=text)
        try:
            data = json.loads((out or "").splitlines()[0])
        except (ValueError, IndexError):
            data = {}
        if code == 0 and data.get("ok") is True:
            self.event(cid, "link", data.get("url") or f"https://claude.ai/code/{chat['ref']}")
            self.event(cid, "done", "Message queued in the Claude session. Replies appear in the Claude app.")
            return
        message = clean(data.get("error") or out or "Claude CLI failed", 300)
        if "is archived" in message:
            self.q("UPDATE chats SET state='archived' WHERE id=?", (cid,), write=True)
        elif "Session not found" in message:
            self.q("UPDATE chats SET state='inaccessible' WHERE id=?", (cid,), write=True)
        self.event(cid, "error", message)


class NewChat(BaseModel):
    provider: str = Field(pattern="^(codex|claude)$")
    title: str = Field(default="", max_length=80)
    environment: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=128)
    routine: str | None = Field(default=None, max_length=64)
    ref: str | None = Field(default=None, max_length=300)  # import an existing conversation


class Message(BaseModel):
    id: str = Field(pattern=r"^[0-9a-fA-F-]{36}$")
    text: str = Field(min_length=1, max_length=MAX_TEXT)


class Rename(BaseModel):
    title: str = Field(min_length=1, max_length=80)


def create_app(config):
    gw = Gateway(config)
    key = config["relay_key"]

    def authorize(authorization: str = Header("")):
        if not secrets.compare_digest(authorization.encode(), f"Bearer {key}".encode()):
            raise HTTPException(401)

    app = FastAPI(dependencies=[Depends(authorize)], docs_url=None, redoc_url=None, openapi_url=None)
    app.state.gateway = gw
    app.state.tasks = set()

    @app.get("/live/status")
    async def status():
        return await gw.status()

    @app.get("/live/chats")
    def chats():
        return [gw.chat(r[0]) for r in gw.q("SELECT id FROM chats ORDER BY updated DESC LIMIT 200")]

    @app.post("/live/chats", status_code=201)
    def new_chat(body: NewChat):
        section = config.get(body.provider)
        if not section:
            raise HTTPException(409, f"{body.provider} is not configured on this relay")
        ref = None
        try:
            if body.ref:
                ref = parse_codex_ref(body.ref) if body.provider == "codex" else parse_claude_ref(body.ref)
        except Reject as exc:
            raise HTTPException(422, str(exc)) from None
        if body.provider == "codex" and not ref and body.environment not in section.get("environments", {}):
            raise HTTPException(422, "Choose a configured Codex environment")
        if body.provider == "claude" and not ref and body.routine not in section.get("routines", {}):
            raise HTTPException(422, "Choose a configured Claude routine")
        if body.model and (body.provider != "codex" or ref or not MODEL.fullmatch(body.model)):
            raise HTTPException(422, "A model can only be chosen for a new Codex conversation")
        chat_id = str(uuid.uuid4())
        now = time.time()
        title = clean(body.title, 80) or ("Imported conversation" if ref else "New conversation")
        gw.q("INSERT INTO chats(id,provider,title,ref,environment,model,routine,created,updated) VALUES (?,?,?,?,?,?,?,?,?)",
             (chat_id, body.provider, title, ref, body.environment, body.model, body.routine, now, now), write=True)
        return gw.chat(chat_id)

    @app.get("/live/chats/{chat_id}")
    def get_chat(chat_id: uuid.UUID):
        view = gw.chat(str(chat_id))
        view["events"] = [dict(zip(("id", "kind", "text", "ts"), r)) for r in
                          gw.q("SELECT id,kind,text,ts FROM events WHERE chat_id=? ORDER BY id", (str(chat_id),))]
        return view

    @app.patch("/live/chats/{chat_id}")
    def rename(chat_id: uuid.UUID, body: Rename):
        gw.chat(str(chat_id))
        gw.q("UPDATE chats SET title=? WHERE id=?", (clean(body.title, 80), str(chat_id)), write=True)
        return gw.chat(str(chat_id))

    @app.delete("/live/chats/{chat_id}", status_code=204)
    def delete(chat_id: uuid.UUID):
        cid = str(chat_id)
        gw.chat(cid)
        if cid in gw.runs:
            raise HTTPException(409, "Stop the running task first")
        for table, col in (("events", "chat_id"), ("sends", "chat_id"), ("chats", "id")):
            gw.q(f"DELETE FROM {table} WHERE {col}=?", (cid,), write=True)

    @app.post("/live/chats/{chat_id}/messages", status_code=202)
    async def message(chat_id: uuid.UUID, body: Message):
        cid = str(chat_id)
        chat = gw.chat(cid)
        if gw.q("SELECT 1 FROM sends WHERE id=?", (body.id.lower(),), one=True):
            return {"status": "duplicate"}  # a retried request never sends twice
        if chat["state"] != "ok":
            raise HTTPException(409, f"This conversation is {chat['state']} and cannot receive messages")
        if cid in gw.runs:
            raise HTTPException(409, "This conversation is already working. Wait or stop it.")
        if len(gw.runs) >= 4:
            raise HTTPException(429, "Too many running tasks")
        provider = (await gw.status()).get(chat["provider"])
        if provider is None:
            raise HTTPException(409, f"{chat['provider']} is not configured on this relay")
        if chat["provider"] == "codex" and not provider["logged_in"]:
            raise HTTPException(409, "Codex is not signed in on the relay host. Run the official login there.")
        if chat["provider"] == "claude" and chat["ref"] and not provider["can_follow_up"]:
            raise HTTPException(409, "The Claude CLI is not signed in on the relay host, so follow-ups are unavailable.")
        gw.q("INSERT INTO sends VALUES (?,?)", (body.id.lower(), cid), write=True)
        gw.runs[cid] = None
        task = asyncio.create_task(gw.send(chat, body.text))
        app.state.tasks.add(task)
        task.add_done_callback(app.state.tasks.discard)
        return {"status": "started"}

    @app.post("/live/chats/{chat_id}/stop")
    def stop(chat_id: uuid.UUID):
        proc = gw.runs.get(str(chat_id))
        if proc is None:
            return {"status": "idle"}
        gw.kill(proc, signal.SIGINT)  # the official CLI sends a turn interrupt on Ctrl-C
        return {"status": "interrupt sent"}

    @app.get("/live/chats/{chat_id}/events")
    async def events(chat_id: uuid.UUID, after: int = 0):
        cid = str(chat_id)
        gw.chat(cid)

        async def stream():
            cursor, last = after, time.monotonic()
            while True:
                rows = gw.q("SELECT id,kind,text FROM events WHERE chat_id=? AND id>? ORDER BY id", (cid, cursor))
                for row in rows:
                    cursor, last = row[0], time.monotonic()
                    yield json.dumps({"id": row[0], "kind": row[1], "text": row[2]}) + "\n"
                    if row[1] == "end":
                        return
                if cid not in gw.runs and not rows:
                    return
                if time.monotonic() - last > 10:
                    yield '{"kind":"heartbeat"}\n'
                    last = time.monotonic()
                await asyncio.sleep(0.3)

        return StreamingResponse(stream(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})

    return app


def factory():
    return create_app(load_config())
