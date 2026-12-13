"""Fixed operations over private Unix sockets. Launch with systemd socket activation."""

import asyncio
import json
import os
import socket
import struct
import sys
from dataclasses import asdict
from pathlib import Path

from codex_cli import CLIError, CodexCLI, CodexCloud
from codex_cli import interrupt_active
from direct import session_reference
from direct_conversations import fire_routine
from dispatch_contract import (safe_approved_text, ExternalRef, NotSubmitted, Reconciliation, ReconciliationStatus,
                               SubmissionUncertain, validate_reference)
from manager import CodexManager, Plan
from owner_actions import decode_spec

MAX_FRAME = 512 * 1024


def frame(data):
    return json.dumps(data, ensure_ascii=True, separators=(",", ":")).encode("ascii") + b"\n"


async def exchange(path, request, on_reference=lambda ref: None, timeout=245):
    async with asyncio.timeout(timeout):
        reader, writer = await asyncio.open_unix_connection(path, limit=MAX_FRAME)
        try:
            encoded = frame(request)
            if len(encoded) > MAX_FRAME:
                raise NotSubmitted("Role request exceeds size bound")
            writer.write(encoded)
            await writer.drain()
            while line := await reader.readline():
                response = json.loads(line)
                if "reference" in response:
                    reference = ExternalRef(**response["reference"])
                    validate_reference(reference)
                    on_reference(reference)
                elif "value" in response:
                    return response["value"]
                elif response.get("error") == "not_submitted":
                    raise NotSubmitted("Isolated role rejected the operation before submission")
                else:
                    raise SubmissionUncertain("Isolated role could not confirm the operation")
        finally:
            writer.close()
    raise SubmissionUncertain("Isolated role disconnected")


class PlannerClient:
    def __init__(self, socket_path):
        self.path = socket_path

    async def propose(self, project, prompt, policy):
        try:
            result = await exchange(self.path, {"method": "propose", "project": project,
                                               "prompt": prompt})
            return Plan.model_validate(result)
        except (OSError, RuntimeError, SubmissionUncertain, NotSubmitted) as exc:
            raise CLIError("Isolated planner unavailable") from exc


class CodexClient:
    def __init__(self, socket_path):
        self.path = socket_path

    async def submit(self, spec):
        return await self.submit_observed(spec)

    async def submit_observed(self, spec, *, remember=lambda ref: None):
        result = await exchange(self.path, {"method": "submit", "spec": asdict(spec)}, remember)
        return ExternalRef(**result)

    async def reconcile(self, spec, reference):
        return Reconciliation(ReconciliationStatus.INDETERMINATE)

    async def follow_up(self, reference, prompt):
        await exchange(self.path, {"method": "follow_up", "reference": asdict(reference), "prompt": prompt})


class ClaudeClient:
    """The relay never receives the dispatcher's GitHub installation tokens."""

    def __init__(self, socket_path):
        self.path = socket_path

    async def publish(self, spec):
        return await exchange(self.path, {"method": "publish", "spec": asdict(spec)})

    async def submit(self, spec):
        result = await exchange(self.path, {"method": "submit", "spec": asdict(spec)})
        return ExternalRef(**result)

    async def reconcile(self, spec, reference):
        result = await exchange(self.path, {"method": "reconcile", "spec": asdict(spec),
                                            "reference": asdict(reference) if reference else None})
        return Reconciliation(ReconciliationStatus(result["status"]),
                              ExternalRef(**result["reference"]) if result["reference"] else None)


class DirectClient:
    def __init__(self, path):
        self.path = path

    async def check(self):
        return await exchange(self.path, {"method": "direct_check"})

    async def send(self, environment, session, model, prompt, remember):
        return await exchange(self.path, {"method": "direct_send", "environment": environment,
                                          "session": session, "model": model, "prompt": prompt},
                              on_reference=lambda ref: remember(ref.identifier), timeout=1810)

    async def start(self, routine, prompt):
        return await exchange(self.path, {"method": "direct_start", "routine": routine, "prompt": prompt})

    async def stop(self):
        return await exchange(self.path, {"method": "direct_stop"})


async def check_direct_account(role, cli):
    try:
        if role == "codex":
            await cli.verify_account()
        else:
            status = json.loads(await cli.run(("auth", "status"), preflight=True))
            if status.get("authMethod") != "claude.ai":
                raise CLIError("Official Claude account sign-in is required")
    except (CLIError, OSError, ValueError, AttributeError) as exc:
        raise NotSubmitted("Official account login is unavailable") from exc


async def send_claude(cli, session, prompt):
    if not session:
        raise NotSubmitted("Select an existing Claude Cloud session")
    await check_direct_account("claude", cli)
    response = json.loads(await cli.run(("-p", "--cloud", session, "--output-format", "json"), prompt=prompt))
    if response.get("ok") is not True or response.get("session_id") != session:
        raise SubmissionUncertain("Claude did not confirm delivery to the selected session")
    return {"session": session}



def make_dispatcher(config):
    from claude_trigger import ClaudeTriggerAdapter, ClaudeTriggerConfig
    from github_dispatch import ScopedGitHub, SpecPublisher
    from github_evidence import is_installation_token

    credentials = Path(os.environ["CREDENTIALS_DIRECTORY"])
    dispatch_token = (credentials / "dispatch-token").read_text().strip()
    target_token = (credentials / "target-read-token").read_text().strip()
    if not all(is_installation_token(token) for token in (dispatch_token, target_token)):
        raise ValueError("Dispatcher credentials must be GitHub App installation tokens")
    repositories = {int(repo): name for repo, name in config["repositories"].items()}
    dispatch_id = config["dispatch_repository_id"]
    trigger = ClaudeTriggerConfig(dispatch_id, config["app_user_id"],
                                  frozenset(repositories) - {dispatch_id},
                                  dispatch_base_branch=config["dispatch_base_branch"])
    github = ScopedGitHub(dispatch_id, repositories, dispatch_token, target_token, enabled=True)
    return SpecPublisher(github, dispatch_id, trigger.dispatch_base_branch), ClaudeTriggerAdapter(trigger, github)


def service(role, config):
    relay_uid, role_uid = config["relay_uid"], config["role_uid"]
    enabled = config.get("enable_live") is True
    if role == "dispatch":
        if enabled and (role_uid in (None, 0, relay_uid) or relay_uid in (None, 0) or os.geteuid() != role_uid):
            raise RuntimeError("GitHub dispatcher must run under its isolated role")
        publisher, claude = make_dispatcher(config) if enabled else (None, None)
    else:
        cli = CodexCLI(Path(config["binary"]), Path(config["home"]), Path(config["cwd"]),
                       enabled=enabled, role_uid=role_uid, relay_uid=relay_uid,
                       binary_sha256=config["binary_sha256"])
        planner = CodexManager(cli)
        cloud = CodexCloud(cli, {int(repo): env for repo, env in config.get("environments", {}).items()})
    lock = asyncio.Lock()

    async def handle(reader, writer):
        client = writer.get_extra_info("socket")
        _, uid, _ = struct.unpack("3i", client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        try:
            if uid != relay_uid:
                raise NotSubmitted("Role peer is unauthorized")
            async with asyncio.timeout(5):
                data = json.loads(await reader.readline())
            method = data.get("method")
            if method == "probe":
                writer.write(frame({"value": {"role": role, "uid": os.geteuid(), "relay_uid": relay_uid,
                                              "enabled": enabled}}))
                return
            if method == "direct_stop" and role == "codex" and enabled and config.get("enable_direct") is True:
                # Answered without the role lock: the running turn holds it.
                writer.write(frame({"value": {"interrupted": interrupt_active()}}))
                return
            if lock.locked() or not enabled:
                raise NotSubmitted("Role is unavailable")
            async with lock, asyncio.timeout(1800 if method == "direct_send" else 240):
                if method in {"direct_check", "direct_send", "direct_start"} and role in {"codex", "claude"}:
                    if config.get("enable_direct") is not True:
                        raise NotSubmitted("Direct role is disabled")
                    if method == "direct_check":
                        await check_direct_account(role, cli)
                        value = {"status": "signed_in"}
                    elif method == "direct_start":
                        prompt = data.get("prompt")
                        routine = (config.get("routines") or {}).get(str(data.get("routine")))
                        if role != "claude" or routine is None or not safe_approved_text(prompt) \
                                or not prompt.strip() or len(prompt) > 4000:
                            raise NotSubmitted("Invalid Claude session start")
                        value = await asyncio.to_thread(fire_routine, routine, prompt, os.geteuid())
                    else:
                        prompt = data.get("prompt")
                        if not safe_approved_text(prompt) or not prompt.strip() or len(prompt) > 4000:
                            raise NotSubmitted("Invalid prompt")
                        session = session_reference(role, data.get("session"))
                        if role == "claude":
                            value = await send_claude(cli, session, prompt)
                        else:
                            value = await cloud.direct(
                                data.get("environment"), session, data.get("model"), prompt,
                                lambda ref: writer.write(frame({"reference": asdict(ref)})),
                            )
                elif role == "manager" and method == "propose":
                    from types import SimpleNamespace

                    policy = SimpleNamespace(**config["projects"][data["project"]])
                    value = (await planner.propose(data["project"], data["prompt"], policy)).model_dump()
                elif role == "codex" and method == "submit":
                    raw = data["spec"]
                    spec = decode_spec(json.dumps(raw), raw["attempt_id"])
                    reference = await cloud.submit_observed(
                        spec, remember=lambda ref: writer.write(frame({"reference": asdict(ref)})))
                    value = asdict(reference)
                elif role == "dispatch" and method in {"publish", "submit", "reconcile"}:
                    raw = data["spec"]
                    spec = decode_spec(json.dumps(raw), raw["attempt_id"])
                    if method == "publish":
                        value = await publisher.publish(spec)
                    elif method == "submit":
                        value = asdict(await claude.submit(spec))
                    else:
                        reference = ExternalRef(**data["reference"]) if data.get("reference") else None
                        if reference is not None:
                            validate_reference(reference)
                        value = asdict(await claude.reconcile(spec, reference))
                elif role == "codex" and method == "follow_up":
                    reference = ExternalRef(**data["reference"])
                    validate_reference(reference)
                    await cloud.follow_up(reference, data["prompt"])
                    value = None
                else:
                    raise NotSubmitted("Role operation is unauthorized")
                writer.write(frame({"value": value}))
        except NotSubmitted:
            writer.write(frame({"error": "not_submitted"}))
        except Exception:
            writer.write(frame({"error": "uncertain"}))
        finally:
            try:
                await writer.drain()
            except OSError:
                pass
            writer.close()

    return handle


async def serve(role, config):
    if os.environ.get("LISTEN_PID") != str(os.getpid()) or os.environ.get("LISTEN_FDS") != "1":
        raise RuntimeError("Exactly one private systemd socket is required")
    expected = {"manager": 10002, "codex": 10003, "dispatch": 10004, "claude": 10005}
    if (os.geteuid() != expected[role] or config["role_uid"] != expected[role]
            or config["relay_uid"] != 10001):
        raise RuntimeError("Role does not have its assigned deployment identity")
    listener = socket.socket(fileno=3)
    server = await asyncio.start_unix_server(service(role, config), sock=listener, limit=MAX_FRAME)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    role = sys.argv[1]
    config_path = Path(sys.argv[2])
    metadata = config_path.stat()
    if role not in {"manager", "codex", "dispatch", "claude"} or metadata.st_uid != 0 or metadata.st_mode & 0o022:
        raise RuntimeError("Role configuration must be root-controlled")
    asyncio.run(serve(role, json.loads(config_path.read_text())))
