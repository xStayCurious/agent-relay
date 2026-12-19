"""Fixed operations over private Unix sockets. Launch with systemd socket activation."""

import asyncio
import json
import logging
import os
import re
import socket
import struct
import sys
from dataclasses import asdict, replace
from pathlib import Path

from codex_cli import (CLIError, LOCAL_SOURCES, CodexCLI, CodexCloud, DirectProblem,
                       diagnostic_hints, direct_reason, thread_id)
from direct import OPTION, clean_text, session_reference
from claude_local import discover_models, project_turn
from dispatch_contract import (safe_approved_text, ExternalRef, NotSubmitted, Reconciliation, ReconciliationStatus,
                               SubmissionUncertain, validate_reference)
from manager import CodexManager, Plan
from owner_actions import decode_spec

MAX_FRAME = 1024 * 1024
LOG = logging.getLogger(__name__)


def frame(data):
    return json.dumps(data, ensure_ascii=True, separators=(",", ":")).encode("ascii") + b"\n"


async def exchange(path, request, on_reference=lambda ref: None):
    async with asyncio.timeout(1860 if request.get("method") == "project_send" else 245):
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
                elif response.get("error") == "direct_problem":
                    raise DirectProblem(response.get("reason"), uncertain=response.get("uncertain") is True)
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

    async def discover(self, operation, *, cursor=None, query="", thread=None):
        async with asyncio.timeout(25):
            return await exchange(self.path, {"method": "direct_discover", "operation": operation,
                                              "cursor": cursor, "query": query, "thread": thread})

    async def project_send(self, environment, session, model, prompt, remember, effort=None):
        request = {"method": "project_send", "environment": environment, "session": session, "model": model, "prompt": prompt}
        if effort is not None:
            request["effort"] = effort
        return await exchange(self.path, request, on_reference=lambda ref: remember(ref.identifier))

    async def send(self, environment, session, model, prompt, remember):
        return await exchange(self.path, {"method": "direct_send", "environment": environment,
                                          "session": session, "model": model, "prompt": prompt},
                              on_reference=lambda ref: remember(ref.identifier))


def discovery_text(value, limit):
    if not isinstance(value, str):
        return None
    return clean_text(value[:limit]).strip() or None


async def discover_codex(cli, data):
    operation, cursor, query = data.get("operation"), data.get("cursor"), data.get("query", "")
    if cursor is not None and (not safe_approved_text(cursor) or not 1 <= len(cursor) <= 2048):
        raise NotSubmitted("Invalid discovery cursor")
    if not safe_approved_text(query) or len(query) > 120:
        raise NotSubmitted("Invalid discovery query")
    await check_direct_account("codex", cli)
    if operation == "conversations":
        result = await cli.read_app_server("thread/list", {
            "currentAccountOnly": True, "sourceKinds": LOCAL_SOURCES, "searchTerm": query or None,
            "sortKey": "updated_at", "limit": 20, "cursor": cursor,
        })
        rows = []
        for entry in result["data"]:
            try:
                identifier = thread_id(entry.get("id"))
            except CLIError:
                continue
            origin = (entry.get("gitInfo") or {}).get("originUrl")
            repo = re.fullmatch(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
                                r"([A-Za-z0-9_-]+/[A-Za-z0-9_.-]+)", origin or "")
            rows.append({"id": identifier, "title": discovery_text(entry.get("name"), 160),
                         "repository": repo[1].removesuffix(".git") if repo else None,
                         "model": discovery_text(entry.get("model"), 128),
                         "updated_at": entry.get("updatedAt")})
        key = "conversations"
    elif operation == "models":
        result = await cli.read_app_server("model/list", {"limit": 20, "cursor": cursor, "includeHidden": False})
        rows = [
            {"id": entry["model"], "title": discovery_text(entry.get("displayName"), 160),
             "description": discovery_text(entry.get("description"), 240), "is_default": entry.get("isDefault") is True,
             "efforts": [e["reasoningEffort"] for e in entry.get("supportedReasoningEfforts") or []
                         if isinstance(e, dict) and e.get("reasoningEffort") in EFFORTS],
             "default_effort": entry.get("defaultReasoningEffort") if entry.get("defaultReasoningEffort") in EFFORTS else None}
            for entry in result["data"]
            if isinstance(entry.get("model"), str) and OPTION.fullmatch(entry["model"]) and not entry.get("hidden")
        ]
        key = "models"
    elif operation == "limits":
        return {"limits": rate_limits(await cli.read_app_server("account/rateLimits/read", None)), "next_cursor": None}
    elif operation == "history":
        identifier = thread_id(data.get("thread"))
        result = await cli.read_app_server("thread/items/list", {
            "threadId": identifier, "limit": 12, "cursor": cursor, "sortDirection": "asc",
        }, local_thread=identifier)
        rows = []
        for entry in result["data"]:
            item = entry["item"]
            role = item["type"]
            if role == "userMessage":
                content = "\n".join(part["text"] for part in item["content"] if part["type"] == "text")
            elif role == "agentMessage":
                content = item["text"]
            else:
                continue
            text = discovery_text(content, 2500)
            if text:
                rows.append({"id": item["id"], "role": "user" if role == "userMessage" else "assistant", "text": text})
        key = "messages"
    else:
        raise NotSubmitted("Unsupported discovery operation")
    next_cursor = result.get("nextCursor")
    if next_cursor is not None and (not safe_approved_text(next_cursor) or not 1 <= len(next_cursor) <= 2048):
        raise CLIError("App-server returned an invalid discovery cursor")
    return {key: rows, "next_cursor": next_cursor}


EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh")


def rate_limits(result):
    """Reduce account/rateLimits/read to the usage windows the owner can act on."""
    def snapshot(value):
        if not isinstance(value, dict):
            return None
        windows = []
        for name in ("primary", "secondary"):
            w = value.get(name)
            if isinstance(w, dict) and isinstance(w.get("usedPercent"), int):
                windows.append({"window": name, "used_percent": max(0, min(w["usedPercent"], 1000)),
                                "window_minutes": w.get("windowDurationMins") if isinstance(w.get("windowDurationMins"), int) else None,
                                "resets_at": w.get("resetsAt") if isinstance(w.get("resetsAt"), int) else None})
        credits = value.get("credits") if isinstance(value.get("credits"), dict) else {}
        return {"name": discovery_text(value.get("limitName") or value.get("limitId"), 80),
                "plan": discovery_text(value.get("planType"), 40),
                "reached": discovery_text(value.get("rateLimitReachedType"), 60),
                "windows": windows,
                "credits": {"has_credits": credits.get("hasCredits") is True, "unlimited": credits.get("unlimited") is True,
                            "balance": discovery_text(credits.get("balance"), 32)} if credits else None}
    if not isinstance(result, dict):
        raise CLIError("App-server returned no rate limits")
    others = result.get("rateLimitsByLimitId") if isinstance(result.get("rateLimitsByLimitId"), dict) else {}
    primary = snapshot(result.get("rateLimits"))
    seen, by_limit = [primary] if primary else [], []
    for _, value in sorted(others.items())[:8]:
        item = snapshot(value)
        # The by-ID map repeats the primary limit; keep each distinct limit once.
        if item and not any((item["name"] and item["name"] == s["name"]) or (item["windows"] == s["windows"] and item["windows"]) for s in seen):
            seen.append(item)
            by_limit.append(item)
    return {"primary": primary,
            "by_limit": by_limit,
            "usage_allowed": result.get("ordinaryUsageAllowed") if isinstance(result.get("ordinaryUsageAllowed"), bool) else None}


async def check_direct_account(role, cli):
    if role == "codex":
        try:
            await cli.verify_account()
        except (CLIError, OSError, ValueError, AttributeError) as exc:
            raise DirectProblem("sign_in") from exc
        return

    try:
        status = json.loads(await cli.run(("auth", "status", "--json"), preflight=True, allow_failure=True))
    except (CLIError, OSError, ValueError) as exc:
        LOG.warning("Claude account status unavailable exception=%s", type(exc).__name__)
        raise DirectProblem("role") from exc
    if (not isinstance(status, dict) or status.get("loggedIn") is not True
            or status.get("authMethod") != "claude.ai" or status.get("apiProvider") != "firstParty"):
        raise DirectProblem("sign_in")


def claude_problem(hints, reason="delivery"):
    hints = hints.split(",")
    for hint, rejection in (("claude-sign-in", "sign_in"), ("claude-policy", "policy"),
                            ("claude-policy-unverified", "network")):
        if hint in hints:
            return DirectProblem(rejection, uncertain=True)
    if any(hint in hints for hint in ("dns", "tls", "connect")):
        reason = "network"
    return DirectProblem(reason, uncertain=True)


async def send_claude(cli, session, prompt):
    if not session:
        raise NotSubmitted("Select an existing Claude Cloud session")
    await check_direct_account("claude", cli)
    try:
        response = json.loads(await cli.run(("-p", "--cloud", session, "--output-format", "json"),
                                            prompt=prompt, allow_failure=True))
    except CLIError as exc:
        raise claude_problem(exc.hints) from exc
    except (OSError, ValueError) as exc:
        raise DirectProblem("delivery", uncertain=True) from exc
    if isinstance(response, dict) and response.get("session_id") == session:
        if response.get("ok") is True:
            return {"session": session}
        if response.get("ok") is False and isinstance(response.get("error"), str):
            detail = response["error"]
            hints = diagnostic_hints(detail.encode("utf-8", errors="replace"))
            problem = claude_problem(hints, direct_reason(detail))
            LOG.warning("Claude Cloud send unconfirmed reason=%s hints=%s", problem.reason, hints)
            raise problem
    raise DirectProblem("delivery", uncertain=True)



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
    discovery_lock = asyncio.Lock()
    project_lock = asyncio.Lock()
    sessions = set()

    async def handle(reader, writer):
        client = writer.get_extra_info("socket")
        _, uid, _ = struct.unpack("3i", client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        method = claimed = None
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
            if method == "direct_discover" and role == "claude" and data.get("operation") == "models":
                if not enabled or config.get("enable_direct") is not True or discovery_lock.locked():
                    raise NotSubmitted("Discovery role is unavailable")
                async with discovery_lock, asyncio.timeout(24):
                    await check_direct_account("claude", cli)
                    writer.write(frame({"value": await discover_models(replace(cli, timeout=20))}))
                return
            if method == "direct_discover" and role == "codex":
                if not enabled or config.get("enable_direct") is not True or lock.locked() or discovery_lock.locked():
                    raise NotSubmitted("Discovery role is unavailable")
                async with discovery_lock, asyncio.timeout(24):
                    writer.write(frame({"value": await discover_codex(cli, data)}))
                return
            project = method == "project_send" and role in {"codex", "claude"}
            lane = project_lock if project else lock
            if lane.locked() or not enabled:
                raise NotSubmitted("Role is unavailable")
            async with lane, asyncio.timeout(1840 if project else 240):
                if project or (method in {"direct_check", "direct_send"} and role in {"codex", "claude"}):
                    if config.get("enable_direct") is not True:
                        raise NotSubmitted("Direct role is disabled")
                    if method == "direct_check":
                        await check_direct_account(role, cli)
                        value = {"status": "signed_in"}
                    else:
                        prompt = data.get("prompt")
                        if not safe_approved_text(prompt) or not prompt.strip() or len(prompt) > (32768 if project else 4000):
                            raise NotSubmitted("Invalid prompt")
                        if role == "claude" and project:
                            await check_direct_account("claude", cli)
                            value = await project_turn(replace(cli, timeout=1800), data.get("session"),
                                                       data.get("model"), data.get("effort"), prompt)
                            writer.write(frame({"value": value}))
                            return
                        session = session_reference(role, data.get("session"))
                        if role == "claude":
                            value = await send_claude(cli, session, prompt)
                        else:
                            if session:
                                if session in sessions:
                                    raise NotSubmitted("Conversation is busy")
                                claimed = session
                                sessions.add(session)

                            def observed(ref):
                                nonlocal claimed
                                claimed = ref.identifier
                                sessions.add(claimed)
                                writer.write(frame({"reference": asdict(ref)}))

                            worker = CodexCloud(replace(cli, timeout=1800), {}) if project else cloud
                            value = await worker.direct(
                                data.get("environment"), session, data.get("model"), prompt,
                                observed, project=project,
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
        except DirectProblem as exc:
            writer.write(frame({"error": "direct_problem", "reason": exc.reason, "uncertain": exc.uncertain}))
        except NotSubmitted:
            writer.write(frame({"error": "not_submitted"}))
        except Exception as exc:
            if role == "codex" and method == "direct_send":
                LOG.warning("Codex Direct role IPC failure exception=%s", type(exc).__name__)
            writer.write(frame({"error": "uncertain"}))
        finally:
            sessions.discard(claimed)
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
