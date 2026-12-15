"""Bounded clients for the pinned official Codex executable."""

import asyncio
import hashlib
import json
import logging
import os
import re
import signal
import stat
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from uuid import UUID

from dispatch_contract import (ExternalRef, NotSubmitted, Reconciliation, ReconciliationStatus,
                               validate_spec)

MAX_OUTPUT = 4 * 1024 * 1024
MAX_LINE = 1024 * 1024
MAX_STDERR = 16 * 1024
VERSION = "codex-cli 0.177.4"
LOCAL_SOURCES = ("cli", "vscode", "exec", "appServer")
LOG = logging.getLogger(__name__)

# Child output can quote prompts, tokens and URLs. Emit only fixed labels.
CLI_HINTS = {
    "stdin-read-failed": (b"failed to read prompt from stdin", b"no prompt provided"),
    "reading-stdin": (b"reading prompt from stdin",),
    "dns": (b"dns error", b"failed to lookup address", b"name resolution", b"no address associated", b"no such host"),
    "tls": (b"certificate", b"tls handshake", b"ssl error"),
    "connect": (b"error sending request", b"failed to connect", b"error trying to connect", b"network is unreachable", b"connection refused"),
    "permission": (b"permission denied", b"operation not permitted"),
    "read-only-filesystem": (b"read-only file system",),
    "missing-path": (b"no such file or directory", b"error finding codex home"),
    "thread-limit": (b"failed to spawn thread", b"resource temporarily unavailable"),
    "sign-in": (b"sign in with chatgpt", b"401 unauthorized", b"token refresh"),
    "claude-sign-in": (b"cloud sessions need a claude.ai sign-in",),
    "claude-policy": (b"disabled by your organization's policy", b"cloud sessions aren't available with"),
    "claude-policy-unverified": (b"couldn't verify your organization's policy",),
    "arguments": (b"unexpected argument", b"invalid value", b"does not support config override"),
    "cloud-submit": (b"before retrying submission",),
}


def diagnostic_hints(output):
    sample = output.lower()
    hints = [label for label, phrases in CLI_HINTS.items() if any(p in sample for p in phrases)]
    return ",".join(hints) or ("unclassified" if output else "none")


class CLIError(RuntimeError):
    def __init__(self, message, *, hints="none"):
        super().__init__(message)
        self.hints = hints


class DirectProblem(Exception):
    def __init__(self, reason, *, uncertain=False):
        self.reason = reason
        self.uncertain = uncertain
        super().__init__(reason)


def direct_reason(message):
    value = message.lower()
    if any(hint in value for hint in ("not logged", "sign in", "unauthorized", "authentication", "token expired", "401")):
        return "sign_in"
    if any(hint in value for hint in ("rate limit", "quota", "too many requests", "429")):
        return "limits"
    if any(hint in value for hint in ("session not found", "thread not found", "archived", "session is missing")):
        return "session"
    if "model" in value and any(hint in value for hint in ("not found", "unavailable", "unsupported", "invalid")):
        return "model"
    if "environment" in value and any(hint in value for hint in ("not found", "unavailable", "inaccessible", "invalid")):
        return "environment"
    if any(hint in value for hint in ("permission", "denied", "policy", "403")):
        return "access"
    return "delivery"


@dataclass(frozen=True)
class CodexCLI:
    executable: Path
    home: Path
    cwd: Path
    enabled: bool = False
    timeout: float = 120
    simulation: bool = False
    role_uid: int | None = None
    relay_uid: int | None = None
    binary_sha256: str | None = None

    def validate_boundary(self):
        if self.simulation:
            return
        if (self.role_uid in (None, 0, self.relay_uid) or self.relay_uid in (None, 0)
                or os.geteuid() != self.role_uid):
            raise CLIError("Codex must run under its isolated service identity")
        binary = self.executable.stat(follow_symlinks=False)
        if (not stat.S_ISREG(binary.st_mode) or binary.st_uid != 0 or binary.st_mode & 0o022
                or not self.binary_sha256):
            raise CLIError("Codex binary must be root-owned, pinned and non-writable")
        with self.executable.open("rb") as executable:
            if hashlib.file_digest(executable, "sha256").hexdigest() != self.binary_sha256:
                raise CLIError("Pinned Codex executable hash mismatch")

    def validate_login_mode(self):
        if self.simulation:
            return
        home = self.home / ".codex"
        if not home.is_dir() or home.is_symlink() or home.stat().st_uid != self.role_uid or home.stat().st_mode & 0o077:
            raise CLIError("Codex requires a private role-owned login directory")
        path = home / "auth.json"
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as auth:
            metadata = os.fstat(auth.fileno())
            if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != self.role_uid
                    or metadata.st_mode & 0o077 or metadata.st_size > 64 * 1024):
                raise CLIError("Unsafe local Codex login file")
            try:
                mode = json.load(auth).get("auth_mode")
            except (ValueError, AttributeError):
                raise CLIError("Invalid local Codex login state") from None
        if mode != "chatgpt":
            raise CLIError("Only official local ChatGPT sign-in is supported")

    def environment(self):
        env = {"HOME": str(self.home), "CODEX_HOME": str(self.home / ".codex"), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
        if self.executable.name == "claude":
            # A root-owned pinned binary must not try to update itself; skip telemetry and error reporting.
            env |= {"DISABLE_AUTOUPDATER": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}
        return env

    async def run(self, args, *, prompt=None, on_event=None, include_stderr=False, preflight=False,
                  allow_failure=False, stdio_rpc=None):
        if not self.enabled:
            raise CLIError("Codex is disabled")
        self.validate_boundary()
        if not all(path.is_absolute() for path in (self.executable, self.home, self.cwd)):
            raise CLIError("CLI paths must be absolute")
        if not 0 < self.timeout <= 1800:
            raise CLIError("Invalid CLI timeout")
        # A dedicated CLI home and fixed environment exclude the relay key, other
        # provider homes, GitHub access and inference API credentials.
        started = monotonic()
        process = stderr_task = None
        stderr_tail = bytearray()
        lines = []
        size = stderr_size = 0
        stage = "spawn"

        async def read_stderr():
            nonlocal stderr_size
            while chunk := await process.stderr.read(4096):
                stderr_size += len(chunk)
                stderr_tail.extend(chunk)
                del stderr_tail[:-MAX_STDERR]

        try:
            async with asyncio.timeout(min(self.timeout, 10) if preflight else self.timeout):
                process = await asyncio.create_subprocess_exec(
                    self.executable, *args, cwd=self.cwd, start_new_session=True,
                    env=self.environment(),
                    stdin=asyncio.subprocess.PIPE if prompt is not None or stdio_rpc else asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT if include_stderr else asyncio.subprocess.PIPE,
                    limit=MAX_OUTPUT if stdio_rpc else MAX_LINE,
                )
                if not include_stderr:
                    stderr_task = asyncio.create_task(read_stderr())
                stdin_error = None
                if stdio_rpc:
                    stage = "app-server"
                    return await stdio_rpc(process)
                elif prompt is not None:
                    stage = "stdin"
                    try:
                        process.stdin.write(prompt.encode())
                        await process.stdin.drain()
                    except (BrokenPipeError, ConnectionResetError) as exc:
                        # An early CLI exit can close stdin before printing its error.
                        stdin_error = exc
                    finally:
                        process.stdin.close()
                stage = "stdout"
                async for line in process.stdout:
                    size += len(line)
                    if size > MAX_OUTPUT:
                        raise CLIError("CLI output limit exceeded")
                    if on_event is not None:
                        try:
                            event = json.loads(line)
                        except (ValueError, UnicodeError):
                            continue
                        if isinstance(event, dict):
                            stage = "event"
                            on_event(event)
                            stage = "stdout"
                    lines.append(line)
                stage = "exit"
                await process.wait()
                if stderr_task is not None:
                    await stderr_task
                if stdin_error is not None:
                    stage = "stdin"
                    raise stdin_error
                if process.returncode and (not allow_failure or not lines):
                    raise CLIError("Provider CLI failed", hints=diagnostic_hints(stderr_tail))
        except (CLIError, OSError, ValueError, TimeoutError) as exc:
            LOG.warning(
                "CLI failure stage=%s exception=%s errno=%s exit=%s elapsed=%.2fs stdin=%s "
                "cwd=%s stdout_bytes=%d stderr_bytes=%d stderr_hints=%s",
                stage, type(exc).__name__, getattr(exc, "errno", None),
                process.returncode if process is not None else None, monotonic() - started,
                "pipe" if prompt is not None or stdio_rpc else "closed", "role-home" if self.cwd == self.home else "configured",
                size, stderr_size, diagnostic_hints(stderr_tail),
            )
            if isinstance(exc, CLIError):
                raise
            raise CLIError("Codex CLI output or execution interrupted") from exc
        finally:
            if stderr_task is not None and not stderr_task.done():
                stderr_task.cancel()
                await asyncio.gather(stderr_task, return_exceptions=True)
            if process is not None and process.returncode is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                # Drain stdout so asyncio can finish waiting even with a full pipe.
                await process.communicate()
        return b"".join(lines)

    async def read_app_server(self, method, params, *, local_thread=None):
        # The installed stdio app server has the local store and model catalog.
        # Its native Cloud client is available through interactive CLI modes only.
        if method not in {"thread/list", "thread/items/list", "model/list", "account/rateLimits/read"}:
            raise CLIError("Unsupported app-server read")
        if method == "thread/items/list" and (not local_thread or params.get("threadId") != local_thread):
            raise CLIError("Local history requires an account-scoped thread check")

        async def rpc(process):
            size = 0

            async def request(number, name, fields, *, initialized=False):
                nonlocal size
                if initialized:
                    process.stdin.write(b'{"method":"initialized"}\n')
                payload = {"id": number, "method": name, "params": fields}
                process.stdin.write(json.dumps(payload).encode() + b"\n")
                await process.stdin.drain()
                async for line in process.stdout:
                    size += len(line)
                    if size > MAX_OUTPUT:
                        raise CLIError("App-server output limit exceeded")
                    event = json.loads(line)
                    if isinstance(event, dict) and event.get("id") == number and "method" not in event:
                        result = event.get("result")
                        if not isinstance(result, dict):
                            raise CLIError("App-server read failed")
                        return result
                raise CLIError("App-server disconnected")

            await request(0, "initialize", {
                "clientInfo": {"name": "agentrelay", "version": "0.1"},
                "capabilities": {"experimentalApi": True},
            })
            if local_thread is not None:
                visible = await request(1, "thread/list", {
                    "currentAccountOnly": True, "includedThreadIds": [local_thread],
                    "sourceKinds": LOCAL_SOURCES, "limit": 1,
                }, initialized=True)
                if not any(isinstance(entry, dict) and entry.get("id") == local_thread
                           for entry in visible.get("data", [])):
                    raise DirectProblem("session")
            result = await request(2, method, params, initialized=local_thread is None)
            process.stdin.close()
            while chunk := await process.stdout.read(4096):
                size += len(chunk)
                if size > MAX_OUTPUT:
                    raise CLIError("App-server output limit exceeded")
            await process.wait()
            if process.returncode:
                raise CLIError("App-server exited unsuccessfully")
            return result

        return await self.run(("app-server", "--stdio", "-c", 'cli_auth_credentials_store="file"'),
                              preflight=True, stdio_rpc=rpc)

    async def verify_account(self):
        if not self.enabled:
            raise CLIError("Codex is disabled")
        self.validate_boundary()
        self.validate_login_mode()
        if (await self.run(("--version",), preflight=True)).decode().strip() != VERSION:
            raise CLIError("Unqualified Codex CLI version")
        status = await self.run(("-c", 'cli_auth_credentials_store="file"', "login", "status"), include_stderr=True, preflight=True)
        if b"Logged in using ChatGPT" not in status.splitlines():
            raise CLIError("Official ChatGPT account sign-in is required")


class CodexCloud:
    def __init__(self, cli, environments):
        self.cli = cli
        self.environments = dict(environments)

    async def submit(self, spec):
        return await self.submit_observed(spec)

    async def submit_observed(self, spec, *, remember=lambda ref: None, observe=lambda event: None):
        try:
            validate_spec(spec)
            if spec.agent != "codex":
                raise ValueError("Wrong agent")
        except ValueError as exc:
            raise NotSubmitted("Invalid Codex task specification") from exc
        env = self.environments.get(spec.repository_id, "")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", env):
            raise NotSubmitted("No approved cloud environment for project")
        try:
            await self.cli.verify_account()
        except (CLIError, OSError) as exc:
            raise NotSubmitted("Codex account or executable did not pass preflight") from exc
        reference = None

        def on_event(event):
            nonlocal reference
            if event.get("type") == "thread.started":
                identified = ExternalRef("codex_thread", thread_id(event.get("thread_id")))
                if reference is not None and identified != reference:
                    raise CLIError("Cloud reported conflicting references")
                remember(identified)
                reference = identified
            observe(event)

        prompt = (
            f"Implement approved AgentRelay task {spec.task_id}, attempt {spec.attempt_id}.\n"
            f"Repository {spec.project}, pinned base {spec.base_sha}. "
            f"Use result branch {spec.result_branch} and open a PR against {spec.base_branch}. "
            "Never merge. Include the following exact lines in the PR body.\n"
            f"Task: {spec.task_id}\nAttempt: {spec.attempt_id}\nSpec: {spec.spec_digest}\n"
            f"Allowed paths: {json.dumps(spec.allowed_paths)}\n"
            f"Approved work:\n{spec.prompt}"
        )
        await self.cli.run(("exec", "-c", 'cli_auth_credentials_store="file"', "--cloud", "--env", env, "--skip-git-repo-check", "--json", "-"),
                           prompt=prompt, on_event=on_event)
        if reference is None:
            raise CLIError("Cloud did not report a thread reference")
        return reference

    async def direct(self, environment, session, model, prompt, remember, *, project=False):
        try:
            if not session and environment and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", environment):
                raise CLIError("Invalid saved environment")
            if model and (session or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", model)):
                raise CLIError("Invalid model")
            if session:
                thread_id(session)
            await self.cli.verify_account()
        except (CLIError, OSError) as exc:
            raise DirectProblem("sign_in") from exc

        args = ["exec", "--cloud", "--skip-git-repo-check", "--json",
                "-c", 'cli_auth_credentials_store="file"']
        if session:
            args += ["resume", session]
        else:
            if environment:
                args += ["--env", environment]
            if model:
                args += ["--model", model]
        reference, reply, completed, problem = None, None, False, None
        usage, rerouted = None, None
        event_stage = "no-events"
        event_hints = "none"

        def receive(event):
            nonlocal reference, reply, completed, problem, event_stage, event_hints, usage, rerouted
            kind = event.get("type")
            if kind == "thread.started":
                event_stage = "thread-started"
                identified = thread_id(event.get("thread_id"))
                if (session or reference) and identified != (session or reference):
                    raise CLIError("Cloud reported a different conversation")
                reference = identified
                remember(ExternalRef("codex_thread", identified))
            if kind == "turn.started":
                event_stage = "turn-started"
            if kind == "item.completed":
                item = event.get("item")
                if project and isinstance(item, dict) and item.get("type") == "error":
                    # The pinned CLI reports a provider model substitution only as this notice.
                    found = REROUTE.match(str(item.get("message", "")))
                    if found:
                        rerouted = {"from": found[1], "to": found[2]}
                if isinstance(item, dict) and item.get("type") == "agent_message" and isinstance(item.get("text"), str):
                    if project and len(item["text"].encode()) > 128 * 1024:
                        raise CLIError("Project response exceeds 128 KiB")
                    reply = item["text"] if project else item["text"][:16000]
            if kind == "turn.completed":
                event_stage = "turn-completed"
                completed = True
                if project:
                    usage = thread_usage(event.get("usage"))
            if kind in {"error", "turn.failed"}:
                event_stage = "turn-failed" if kind == "turn.failed" else "provider-error"
                error = event.get("error", event)
                message = error.get("message", "") if isinstance(error, dict) else str(error)
                message = str(message)
                problem = direct_reason(message)
                event_hints = diagnostic_hints(message.encode("utf-8", errors="replace"))

        cli_failed = False
        try:
            await self.cli.run((*args, "-"), prompt=prompt, on_event=receive)
        except (CLIError, OSError):
            cli_failed = True
        if cli_failed or problem or not reference or not completed:
            LOG.warning(
                "Codex Direct uncertain event_stage=%s thread_seen=%s completed=%s reply_seen=%s "
                "cli_failed=%s reason=%s event_hints=%s resume=%s explicit_env=%s explicit_model=%s",
                event_stage, reference is not None, completed, reply is not None,
                cli_failed, problem or "delivery", event_hints,
                bool(session), bool(environment and not session), bool(model),
            )
            raise DirectProblem(problem or "delivery", uncertain=True)
        if project:
            return {"session": reference, "text": reply, "usage": usage, "rerouted": rerouted}
        return {"session": reference, "text": reply}

    async def reconcile(self, spec, reference):
        # The tested CLI resume path submits a turn. Recovery uses read-only GitHub
        # evidence or owner inspection of the known thread in the Cloud UI.
        return Reconciliation(ReconciliationStatus.INDETERMINATE)

    async def follow_up(self, reference, prompt, *, observe=lambda event: None):
        if reference.kind != "codex_thread" or not 1 <= len(prompt) <= 4000:
            raise CLIError("Invalid Cloud follow-up")
        session = thread_id(reference.identifier)
        await self.cli.verify_account()
        await self.cli.run(("exec", "--cloud", "--skip-git-repo-check", "--json", "-c", 'cli_auth_credentials_store="file"', "resume", session, "-"),
                           prompt=prompt, on_event=observe)


REROUTE = re.compile(r"model rerouted: ([A-Za-z0-9][A-Za-z0-9_.:-]{0,127}) -> ([A-Za-z0-9][A-Za-z0-9_.:-]{0,127})")
USAGE_FIELDS = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens", "reasoning_output_tokens")


def thread_usage(value):
    """turn.completed usage: the thread's cumulative totals, or None when the provider reported none."""
    if not isinstance(value, dict):
        return None
    totals = {k: value[k] for k in USAGE_FIELDS
              if isinstance(value.get(k), int) and not isinstance(value.get(k), bool) and 0 <= value[k] < 10**12}
    return totals if any(totals.values()) else None


def thread_id(value):
    try:
        identifier = str(UUID(value))
    except (AttributeError, TypeError, ValueError) as exc:
        raise CLIError("Invalid Codex thread ID") from exc
    if value != identifier:
        raise CLIError("Invalid Codex thread ID")
    return identifier
