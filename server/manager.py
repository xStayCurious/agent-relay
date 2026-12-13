"""Turn a local Codex proposal into owner-approved, policy-bound work."""

import hashlib
import json
import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from uuid import UUID, uuid5

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from dispatch import transition
from dispatch_contract import DispatchSpec, safe_approved_text, safe_path, spec_digest, validate_spec
from projects import canonical_project

Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,31}$")]
def approved_text(value):
    if not safe_approved_text(value):
        raise ValueError("Text contains unsafe characters")
    return value


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
                 BeforeValidator(approved_text)]
Checks = Annotated[list[Text], Field(min_length=1, max_length=12)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class PlanTask(StrictModel):
    id: Identifier
    objective: Text
    agent: Literal["codex", "claude"]
    dependencies: Annotated[list[Identifier], Field(max_length=20)]
    allowed_paths: Annotated[list[Text], Field(min_length=1, max_length=25)]
    acceptance_criteria: Checks
    testing: Checks


class Plan(StrictModel):
    project: Text
    objective: Text
    requirements: Checks
    tasks: Annotated[list[PlanTask], Field(min_length=1, max_length=20)]
    integration_order: Annotated[list[Identifier], Field(min_length=1, max_length=20)]


@dataclass(frozen=True)
class ProjectPolicy:
    repository_id: int
    base_branch: str
    base_sha: str
    allowed_roots: tuple[str, ...]
    agents: frozenset[str]
    required_checks: tuple[tuple[str, int], ...] = ()
    result_author_ids: frozenset[int] = frozenset()


def within(path, roots):
    return any(path == root or PurePosixPath(root) in PurePosixPath(path).parents for root in roots)


def validate(plan, project, policy):
    if canonical_project(plan.project) != project:
        raise ValueError("Wrong project")
    if (not re.fullmatch(r"[0-9a-f]{40}", policy.base_sha) or policy.repository_id <= 0
            or not safe_path(policy.base_branch)
            or not all(safe_path(root) for root in policy.allowed_roots)):
        raise ValueError("Invalid project registry entry")
    tasks = {task.id: task for task in plan.tasks}
    if len(tasks) != len(plan.tasks) or sorted(plan.integration_order) != sorted(tasks):
        raise ValueError("Integration order must contain each task exactly once")
    seen = set()
    for name in plan.integration_order:
        task = tasks[name]
        if len(set(task.dependencies)) != len(task.dependencies) or not set(task.dependencies) <= seen:
            raise ValueError("Dependencies must be unique and earlier in integration order")
        if task.agent not in policy.agents:
            raise ValueError("Agent outside the authorized project policy")
        if len(set(task.allowed_paths)) != len(task.allowed_paths) or any(
            not safe_path(path) or not within(path, policy.allowed_roots) for path in task.allowed_paths
        ):
            raise ValueError("Task scope is outside the project policy")
        seen.add(name)


def policy_revision(policy):
    return digest(canonical({
        "repository_id": policy.repository_id, "base_branch": policy.base_branch,
        "base_sha": policy.base_sha, "allowed_roots": policy.allowed_roots,
        "agents": sorted(policy.agents), "required_checks": policy.required_checks,
        "result_author_ids": sorted(policy.result_author_ids),
    }))


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class CodexManager:
    def __init__(self, cli):
        self.cli = cli

    async def propose(self, project, prompt, policy):
        await self.cli.verify_account()
        context = canonical({"project": project, "owner_request": prompt,
                             "allowed_roots": policy.allowed_roots, "agents": sorted(policy.agents)})
        with TemporaryDirectory() as directory:
            root = Path(directory)
            schema = root / "schema.json"
            output = root / "plan.json"
            schema.write_text(canonical(Plan.model_json_schema()))
            await self.cli.run(
                ("exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral",
                 "--ignore-user-config", "--ignore-rules", "--disable", "shell_tool",
                 "--disable", "unified_exec", "--disable", "hooks", "--disable", "apps",
                 "--disable", "multi_agent", "--disable", "multi_agent_v2",
                 "-c", 'web_search="disabled"', "-c", 'cli_auth_credentials_store="file"',
                 "--output-schema", str(schema),
                 "--output-last-message", str(output), "--json", "-"),
                prompt=(
                    "Propose a development plan matching the schema from the following data. "
                    "Do not use tools or execute commands. Testing and acceptance requirements are text. "
                    "Only use the supplied project, path roots, and agents.\n" + context
                ),
            )
            with output.open("rb") as result:
                data = result.read(64 * 1024 + 1)
            if len(data) > 64 * 1024:
                raise ValueError("Plan output too large")
            return Plan.model_validate_json(data)


def install(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS plans(
            id TEXT PRIMARY KEY, project TEXT NOT NULL, body TEXT NOT NULL,
            digest TEXT NOT NULL, policy_revision TEXT NOT NULL, approved INTEGER NOT NULL DEFAULT 0
        )
    """)
    columns = {row[1] for row in db.execute("PRAGMA table_info(plans)")}
    if "request_digest" not in columns:
        db.execute("ALTER TABLE plans ADD COLUMN request_digest TEXT")
    if "runtime_mode" not in columns:
        db.execute("ALTER TABLE plans ADD COLUMN runtime_mode TEXT NOT NULL DEFAULT 'mock'")


def save_plan(db, plan_id, project, plan, policy, request_digest=None, runtime_mode="mock"):
    body = canonical(plan.model_dump())
    fingerprint = digest(body)
    db.execute("INSERT INTO plans VALUES (?,?,?,?,?,0,?,?)",
               (plan_id, project, body, fingerprint, policy_revision(policy), request_digest, runtime_mode))
    return fingerprint


def approve_plan(db, plan_id, plan, policy):
    tasks = {task.id: task for task in plan.tasks}
    uids = {name: str(uuid5(UUID(plan_id), name)) for name in plan.integration_order}
    for name in plan.integration_order:
        task = tasks[name]
        uid = uids[name]
        prompt = canonical({"plan_objective": plan.objective, "requirements": plan.requirements,
                            "task": task.model_dump(), "plan_id": plan_id})
        dependencies = tuple(uids[dependency] for dependency in task.dependencies)
        # The approval pins the exact stored task spec. The attempt UUID is filled
        # by the relay when the task is leased for the first time.
        branch = f"{task.agent}/agentrelay-{uid}"
        spec = DispatchSpec(uid, "", plan.project, policy.repository_id, policy.base_branch,
                            policy.base_sha, branch, None, "", prompt, tuple(task.allowed_paths),
                            dependencies, tuple(task.acceptance_criteria), tuple(task.testing), task.agent)
        spec = replace(spec, spec_digest=spec_digest(spec))
        validate_spec(spec, require_attempt=False)
        status = "blocked" if dependencies else "queued"
        db.execute("INSERT INTO requests VALUES (?,?,?)", (uid, plan.project, prompt))
        db.execute("INSERT INTO tasks(id,status,attempt) VALUES (?,?,1)", (uid, status))
        db.execute("INSERT INTO planned_tasks VALUES (?,?,?,?,?)",
                   (uid, plan_id, name, task.agent, canonical(asdict(spec))))
        db.executemany("INSERT INTO prerequisites VALUES (?,?)",
                       ((uid, uids[dependency]) for dependency in task.dependencies))
        transition(db, uid, 1, status)
    db.execute("UPDATE plans SET approved=1 WHERE id=?", (plan_id,))
    return uids
