"""Bounded clients for the pinned official Codex executable."""

import asyncio
import json
import os
import re
import signal
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from dispatch_contract import ExternalRef

MAX_OUTPUT = 512 * 1024
MAX_LINE = 64 * 1024
VERSION = "codex-cli 0.177.4"


class CLIError(RuntimeError):
    pass


@dataclass(frozen=True)
class CodexCLI:
    executable: Path
    home: Path
    cwd: Path
    enabled: bool = False
    timeout: float = 120

    async def run(self, args, *, prompt=None, on_event=None, include_stderr=False, preflight=False):
        if not self.enabled:
            raise CLIError("Codex is disabled")
        if not all(path.is_absolute() for path in (self.executable, self.home, self.cwd)):
            raise CLIError("CLI paths must be absolute")
        if not 0 < self.timeout <= 120:
            raise CLIError("Invalid CLI timeout")
        # A dedicated CLI home and fixed environment exclude the relay key, other
        # provider homes, GitHub access and inference API credentials.
        process = await asyncio.create_subprocess_exec(
            self.executable, *args, cwd=self.cwd, start_new_session=True,
            env={"HOME": str(self.home), "CODEX_HOME": str(self.home / ".codex"),
                 "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
            stdin=asyncio.subprocess.PIPE if prompt is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT if include_stderr else asyncio.subprocess.DEVNULL,
            limit=MAX_LINE,
        )
        lines = []
        size = 0
        try:
            async with asyncio.timeout(min(self.timeout, 10) if preflight else self.timeout):
                if prompt is not None:
                    process.stdin.write(prompt.encode())
                    await process.stdin.drain()
                    process.stdin.close()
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
                            on_event(event)
                    lines.append(line)
                if await process.wait():
                    raise CLIError("Codex CLI failed")
        except (OSError, ValueError, TimeoutError) as exc:
            raise CLIError("Codex CLI output or execution interrupted") from exc
        finally:
            if process.returncode is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                # Drain stdout so asyncio can finish waiting even with a full pipe.
                await process.communicate()
        return b"".join(lines)

    async def verify_account(self):
        if (await self.run(("--version",), preflight=True)).decode().strip() != VERSION:
            raise CLIError("Unqualified Codex CLI version")
        status = await self.run(("login", "status"), include_stderr=True, preflight=True)
        if b"Logged in using ChatGPT" not in status.splitlines():
            raise CLIError("Official ChatGPT account sign-in is required")


class CodexCloud:
    def __init__(self, cli, environments):
        self.cli = cli
        self.environments = dict(environments)

    async def submit(self, spec):
        return await self.submit_observed(spec)

    async def submit_observed(self, spec, *, remember=lambda ref: None, observe=lambda event: None):
        env = self.environments.get(spec.repository_id, "")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", env):
            raise CLIError("No approved cloud environment for project")
        await self.cli.verify_account()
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
        await self.cli.run(("exec", "--cloud", "--env", env, "--json", "-"),
                           prompt=prompt, on_event=on_event)
        if reference is None:
            raise CLIError("Cloud did not report a thread reference")
        return reference

    async def reconcile(self, spec, reference):
        # The tested CLI resume path submits a turn. Recovery uses read-only GitHub
        # evidence or owner inspection of the known thread in the Cloud UI.
        return None

    async def follow_up(self, reference, prompt, *, observe=lambda event: None):
        if reference.kind != "codex_thread" or not 1 <= len(prompt) <= 4000:
            raise CLIError("Invalid Cloud follow-up")
        session = thread_id(reference.identifier)
        await self.cli.verify_account()
        await self.cli.run(("exec", "--cloud", "--json", "resume", session, "-"),
                           prompt=prompt, on_event=observe)


def thread_id(value):
    try:
        identifier = str(UUID(value))
    except (AttributeError, TypeError, ValueError) as exc:
        raise CLIError("Invalid Codex thread ID") from exc
    if value != identifier:
        raise CLIError("Invalid Codex thread ID")
    return identifier
