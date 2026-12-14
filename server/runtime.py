"""Explicit deployment modes and validation for the shipped application factory."""
import asyncio
import json
import os
import re
import stat
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from direct import Direct, load_profiles
from dispatch_contract import is_sha, safe_approved_text, safe_path, valid_branch
from github_evidence import GitHubReader, is_installation_token
from manager import ProjectPolicy
from projects import canonical_project
from role_ipc import ClaudeClient, CodexClient, DirectClient, PlannerClient, exchange
from simulation import Simulation, SimulatedAdapter, SimulatedPlanner


class ProjectConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    repository_id: int = Field(gt=0)
    base_branch: str
    base_sha: str
    allowed_roots: list[str] = Field(min_length=1, max_length=25)
    agents: list[Literal["codex", "claude"]] = Field(min_length=1, max_length=2)
    required_checks: dict[str, int] = Field(min_length=1)
    result_author_ids: list[int] = Field(min_length=1)

    def policy(self):
        if (not valid_branch(self.base_branch) or not is_sha(self.base_sha)
                or not all(safe_path(path) for path in self.allowed_roots)
                or any(not safe_approved_text(name) or not name.strip() or identity <= 0
                       for name, identity in self.required_checks.items())
                or any(identity <= 0 for identity in self.result_author_ids)):
            raise ValueError("Invalid project policy")
        return ProjectPolicy(self.repository_id, self.base_branch, self.base_sha, tuple(self.allowed_roots),
                             frozenset(self.agents), tuple(sorted(self.required_checks.items())),
                             frozenset(self.result_author_ids))


class Registry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    projects: dict[str, ProjectConfig] = Field(min_length=1, max_length=50)


def private_file(path, limit=4096):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        metadata = os.fstat(source.fileno())
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o037
                or metadata.st_uid not in (0, os.getuid()) or metadata.st_size > limit):
            raise ValueError("Unsafe deployment credential file")
        data = source.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Deployment credential file too large")
        return data.decode("ascii").strip()


def credential(env, name, *, required=False, file_only=False):
    direct = env.get(name, "")
    filename = env.get(name + "_FILE", "")
    if direct and (filename or file_only):
        raise ValueError(f"Use only the {name} credential file")
    value = private_file(filename) if filename else direct
    if required and not value:
        raise ValueError(f"{name} is required")
    return value or None


def load_registry(filename):
    with open(filename, "rb") as source:
        data = source.read(128 * 1024 + 1)
    if len(data) > 128 * 1024:
        raise ValueError("Project registry exceeds its size limit")
    try:
        entries = Registry.model_validate_json(data).projects
        policies = {name: entry.policy() for name, entry in entries.items()}
        if any(name != canonical_project(name) for name in entries):
            raise ValueError("Project identifiers must be canonical")
        if len({entry.repository_id for entry in entries.values()}) != len(entries):
            raise ValueError("Duplicate repository ID")
    except ValueError:
        # Do not echo operator configuration through a deployment log.
        raise ValueError("Invalid project registry") from None
    return policies


def role_wiring(required_roles, roles=None):
    relay_uid = os.getuid()
    if relay_uid != 10001:
        raise ValueError("Role mode requires relay UID 10001")
    if roles is None:
        roles = {"manager": 10002, "codex": 10003, "dispatch": 10004}
    paths = {}
    for role in roles:
        path = Path("/run") / f"agentrelay-{role}.sock"
        info = path.stat(follow_symlinks=False)
        if not stat.S_ISSOCK(info.st_mode) or info.st_uid != relay_uid or info.st_gid != 10001 or info.st_mode & 0o007:
            raise ValueError("Unsafe role socket ownership or permissions")
        paths[role] = path

    async def probes():
        async def check(role, uid):
            async with asyncio.timeout(5):
                result = await exchange(paths[role], {"method": "probe"})
            if result != {"role": role, "uid": uid, "relay_uid": relay_uid,
                          "enabled": role in required_roles}:
                raise ValueError("Unexpected role UID or activation state")
            return result

        return {"roles": await asyncio.gather(*(check(role, uid) for role, uid in roles.items()))}

    return paths, probes


def options(env=None):
    env = os.environ if env is None else env
    mode = env.get("RELAY_MODE", "mock")
    if mode not in {"mock", "simulation", "role-check", "pilot", "direct"}:
        raise ValueError("Unknown relay mode")
    if env.get("RELAY_ENABLE_LIVE") and (
        mode not in {"pilot", "direct"} or env["RELAY_ENABLE_LIVE"] != "owner-approved"
    ):
        raise ValueError("Invalid live execution gate")
    if mode in {"pilot", "direct"} and env.get("RELAY_ENABLE_LIVE") != "owner-approved":
        raise ValueError("Live execution requires explicit owner activation")
    key = credential(env, "RELAY_KEY", required=True, file_only=mode != "mock")
    owner = credential(env, "RELAY_OWNER_KEY", required=mode != "mock", file_only=mode != "mock")
    if not re.fullmatch(r"[0-9a-f]{64}", key) or (
        owner is not None and (owner == key or not re.fullmatch(r"[0-9a-f]{64}", owner))
    ):
        raise ValueError("Relay and owner keys must be distinct 32-byte hex values")
    kwargs = {"owner_key": owner, "runtime_mode": mode}
    if mode == "mock":
        return env.get("RELAY_DB", "relay.db"), key, kwargs
    if mode == "direct":
        path = env.get("RELAY_DB", "relay.db")
        profiles_file = env.get("RELAY_DIRECT_PROFILES_FILE")
        profiles = load_profiles(profiles_file) if profiles_file else {}
        configured = env.get("RELAY_DIRECT_PROVIDERS", "").strip()
        providers = ({name.strip() for name in configured.split(",")} if configured
                     else {p.provider for p in profiles.values()} or {"codex"})
        uids = {"codex": 10003, "claude": 10005}
        if not providers <= uids.keys():
            raise ValueError("Choose codex and/or claude as Direct provider roles")
        paths, probes = role_wiring(providers, {provider: uids[provider] for provider in providers})
        kwargs.update(direct=Direct(path, profiles, {name: DirectClient(sock) for name, sock in paths.items()}),
                      probes=probes)
        if env.get("RELAY_PROJECT_TEMPLATE"):
            from project_pilot import PilotGitHub, ProjectPilot

            if "codex" not in providers:
                raise ValueError("Project pilot requires the Codex Direct role")
            token = credential(env, "RELAY_PROJECT_TOKEN", required=True, file_only=True)
            github = PilotGitHub(env["RELAY_PROJECT_OWNER"], env["RELAY_PROJECT_TEMPLATE"], token)
            kwargs["pilot"] = ProjectPilot(path, github, kwargs["direct"].clients["codex"])
        return path, key, kwargs
    policies = load_registry(env["RELAY_PROJECTS_FILE"])
    kwargs["projects"] = policies
    if mode == "simulation":
        if any(policy.agents != {"codex", "claude"} for policy in policies.values()):
            raise ValueError("Simulation requires both simulated agents")
        simulation = Simulation(policies)
        kwargs.update(planner=SimulatedPlanner(), github=simulation, publisher=simulation, simulator=simulation,
                      adapters={name: SimulatedAdapter(name) for name in ("codex", "claude")})
    else:
        required = set()
        if mode == "pilot":
            agents = set().union(*(policy.agents for policy in policies.values()))
            required = {"manager"} | ({"codex"} if "codex" in agents else set()) | (
                {"dispatch"} if "claude" in agents else set()
            )
        paths, probes = role_wiring(required)
        kwargs["probes"] = probes
        if mode == "pilot":
            token = credential(env, "RELAY_GITHUB_READ_TOKEN", required=True, file_only=True)
            if not is_installation_token(token):
                raise ValueError("Use a short-lived GitHub App installation token")
            claude = ClaudeClient(paths["dispatch"])
            kwargs.update(planner=PlannerClient(paths["manager"]),
                          adapters={"codex": CodexClient(paths["codex"]), "claude": claude},
                          publisher=claude, github=GitHubReader(token, frozenset(policies)))
    return env.get("RELAY_DB", "relay.db"), key, kwargs
