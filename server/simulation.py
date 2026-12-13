"""Deterministic, network-free orchestration used by the simulation deployment."""
import asyncio
import hashlib

from dispatch import connect, transition
from dispatch_contract import (ExternalRef, Reconciliation, ReconciliationStatus,
                               spec_document, validate_spec)
from github_evidence import EvidenceError, verify, verify_dependency_base
from manager import Plan, policy_revision
from owner_actions import decode_spec, update_template


def revision(value):
    return hashlib.sha1(value.encode(), usedforsecurity=False).hexdigest()


class SimulatedPlanner:
    async def propose(self, project, prompt, policy):
        def task(name, agent, dependencies, objective):
            return {"id": name, "agent": agent, "dependencies": dependencies, "objective": objective,
                    "allowed_paths": [policy.allowed_roots[0]], "acceptance_criteria": ["Simulated evidence verifies"],
                    "testing": ["Deterministic checks only. No external provider or GitHub PR."]}

        return Plan.model_validate({
            "project": project, "objective": "SIMULATION — " + prompt[:1900],
            "requirements": ["Exercise the orchestration workflow without sending work outside this relay."],
            "integration_order": ["codex-task", "claude-task"],
            "tasks": [
                task("codex-task", "codex", [], "Simulate implementation of the development request"),
                task("claude-task", "claude", ["codex-task"], "Simulate follow-up on the verified prerequisite"),
            ],
        })


class SimulatedAdapter:
    def __init__(self, agent):
        self.agent = agent

    async def submit(self, spec):
        validate_spec(spec, published=self.agent == "claude")
        if spec.agent != self.agent:
            raise ValueError("Wrong simulation adapter")
        await asyncio.sleep(1.4)
        if self.agent == "codex":
            return ExternalRef("codex_thread", spec.attempt_id)
        return ExternalRef("github_dispatch_pr", "1:" + str(int(spec.attempt_id.replace("-", "")[:15], 16) + 1))

    async def reconcile(self, spec, reference):
        return Reconciliation(ReconciliationStatus.INDETERMINATE)


class ScenarioEvidence:
    """Synthetic repository read model. Scope, ancestry and checks still use the verifier."""

    def __init__(self, spec, policy, *, prerequisites=(), new_base=None):
        self.spec = spec
        self.policy = policy
        self.new_base = new_base
        self.prerequisites = prerequisites
        self.head = revision(f"SIMULATED RESULT:{spec.attempt_id}:{spec.spec_digest}")

    def get(self, path):
        spec = self.spec
        repo = f"repos/{spec.project}"
        if path == repo:
            return {"id": spec.repository_id}
        if path.startswith(repo + "/compare/"):
            ancestor, descendant = path.split("/compare/")[1].split("?")[0].split("...")
            expected = {spec.base_sha, *self.prerequisites}
            if ancestor not in expected or descendant != (self.new_base or self.head):
                raise EvidenceError("Invalid simulated ancestry")
            return {"status": "ahead", "merge_base_commit": {"sha": ancestor}}
        if path == f"{repo}/git/ref/heads/{spec.base_branch}" and self.new_base:
            return {"object": {"sha": self.new_base}}
        if path == f"{repo}/git/ref/heads/{spec.result_branch}":
            return {"object": {"sha": self.head}}
        if path.startswith(repo + "/commits/"):
            checks = [{"name": name, "app": {"id": app}, "status": "completed",
                       "head_sha": self.head, "conclusion": "success"}
                      for name, app in self.policy.required_checks]
            return {"check_runs": checks, "total_count": len(checks)}
        if path.endswith("/files?per_page=100"):
            return [{"filename": spec.allowed_paths[0]}]
        if path == repo + "/pulls/1":
            return {"state": "open", "draft": False, "user": {"id": min(self.policy.result_author_ids)},
                    "changed_files": 1, "body": f"Task: {spec.task_id}\nAttempt: {spec.attempt_id}\nSpec: {spec.spec_digest}",
                    "base": {"repo": {"id": spec.repository_id}, "ref": spec.base_branch, "sha": spec.base_sha},
                    "head": {"repo": {"id": spec.repository_id}, "ref": spec.result_branch, "sha": self.head}}
        raise EvidenceError("No such simulated GitHub record")


class Simulation:
    def __init__(self, policies):
        self.policies = policies
        self.revisions = {name: policy_revision(policy) for name, policy in policies.items()}

    async def publish(self, spec):
        validate_spec(spec)
        return hashlib.sha1(spec_document(spec), usedforsecurity=False).hexdigest()

    def get(self, path):
        raise EvidenceError("Simulation verifies its evidence automatically")

    def advance(self, path):
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("""
                SELECT t.id,t.attempt,t.status,a.attempt_id,COALESCE(a.spec,p.spec),plan.policy_revision
                FROM tasks t JOIN planned_tasks p ON p.task_id=t.id JOIN plans plan ON p.plan_id=plan.id
                LEFT JOIN execution_attempts a ON a.task_id=t.id AND a.ordinal=t.attempt
                WHERE plan.runtime_mode='simulation' AND t.status IN ('submitted','blocked')
            """).fetchall()
            for uid, ordinal, status, attempt_id, document, approved_revision in rows:
                spec = decode_spec(document, attempt_id or "")
                if self.revisions.get(spec.project) != approved_revision:
                    continue
                policy = self.policies[spec.project]
                if status == "submitted":
                    evidence = ScenarioEvidence(spec, policy)
                    sha = verify(evidence, spec, policy, 1)
                    db.execute("INSERT INTO results VALUES (?,?,?)", (attempt_id, 1, sha))
                    db.execute("UPDATE execution_attempts SET phase='completed' WHERE attempt_id=?", (attempt_id,))
                    transition(db, uid, ordinal, "completed")
                else:
                    heads = tuple(sha for (sha,) in db.execute("""
                        SELECT r.head_sha FROM prerequisites d JOIN tasks earlier ON earlier.id=d.required_id
                        JOIN execution_attempts a ON a.task_id=earlier.id AND a.ordinal=earlier.attempt
                        JOIN results r ON r.attempt_id=a.attempt_id
                        WHERE d.task_id=? AND earlier.status='completed' ORDER BY earlier.id
                    """, (uid,)))
                    if not heads or len(heads) != len(spec.dependencies):
                        continue
                    base = revision("SIMULATED MERGE:" + spec.base_sha + "".join(heads))
                    evidence = ScenarioEvidence(spec, policy, prerequisites=heads, new_base=base)
                    verify_dependency_base(evidence, spec, base, heads)
                    update_template(db, spec, ordinal, base_sha=base)
