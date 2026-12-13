"""Plan validation: resolve layers, enforce policy and capabilities, never substitute, produce a digest."""

import hashlib
import json
from dataclasses import dataclass, field

from .capabilities import Cap, Support, control_state, descriptor
from .catalog import CatalogError, ModelUnavailable
from .config import AUTO, ConfigError, Approval, PolicyViolation, enforce, required_approval, resolve
from .connections import ConnectionError_, require_usable
from .conversations import Blocked, Continuation, check_selectable, plan_continuation
from .modes import Mode

NOT_ACTIONABLE = {Support.UNSUPPORTED, Support.UNKNOWN}


class PlanRejected(ConfigError):
    def __init__(self, errors):
        super().__init__("; ".join(f"{task}: {', '.join(messages)}" for task, messages in errors.items()))
        self.errors = errors


@dataclass(frozen=True)
class TaskRequest:
    task_id: str
    repository_id: int
    project_id: str
    profile_id: str | None = None
    overrides: dict = field(default_factory=dict)  # the per-task layer


@dataclass(frozen=True)
class ApprovedTask:
    task_id: str
    values: dict
    provenance: dict
    approval: Approval
    continuation: str
    notes: tuple


def profile_layer(profile):
    if profile is None:
        return {}
    pick = lambda value: None if value in (None, AUTO) else value
    return {"provider": pick(profile.provider), "model": pick(profile.model), "effort": profile.effort,
            "environment_id": profile.environment, "permissions": profile.permissions}


def _one(task, *, mode, base_layers, profiles, policy, connections, catalogs, conversations):
    errors, notes = [], []
    owner_declared = False
    profile = None
    if task.profile_id is not None:
        profile = profiles.get(task.profile_id)
        if profile is None:
            return ["unknown agent profile"], None
        if not profile.enabled:
            return [f"agent profile {profile.name!r} is disabled"], None
    layers = {**base_layers, "profile": profile_layer(profile), "task": task.overrides}
    try:
        resolved = resolve(layers)
        enforce(resolved, policy, repository_id=task.repository_id)
    except (ConfigError, PolicyViolation) as exc:
        return [str(exc)], None
    values, provenance = dict(resolved.values), dict(resolved.provenance)
    connection = connections.get(values.get("connection_id"))
    if connection is None:
        return ["no connection selected"], None
    try:
        require_usable(connection, "worker")
    except ConnectionError_ as exc:
        return [str(exc)], None
    if values.get("provider") not in (None, connection.provider):
        errors.append(f"provider {values['provider']!r} does not match the connection's {connection.provider!r}")
    d = descriptor(connection.provider)
    if task.repository_id not in policy.allowed_repositories or (
            connection.repositories and task.repository_id not in connection.repositories):
        errors.append("repository is not reachable from this connection")

    # Continuing a conversation keeps the provider's own model and effort.
    continuation = "new"
    conversation_id = values.get("conversation_id")
    if conversation_id is not None:
        conversation = conversations.get(conversation_id)
        if conversation is None:
            return ["unknown conversation"], None
        try:
            notes.extend(check_selectable(conversation, project_id=task.project_id,
                                          connection_id=connection.id))
        except Blocked as exc:
            return [str(exc)], None
        plan = plan_continuation(conversation, "continue")
        if plan.kind is Continuation.UNAVAILABLE:
            return [f"cannot continue this conversation: {plan.label}"], None
        continuation = plan.kind.value
        if control_state(d, Cap.CHANGE_MODEL_ON_FOLLOW_UP, gates_cleared=frozenset(d.gates)).support in NOT_ACTIONABLE:
            for name in ("model", "effort"):
                if name in values:
                    if provenance[name] in {"profile", "session", "task"}:
                        errors.append(f"{connection.provider} cannot change {name} when continuing a conversation")
                    else:
                        del values[name], provenance[name]
                        notes.append(f"{name} is inherited from the conversation")
    elif d.cell(Cap.EXECUTOR_SLOTS).support is Support.DOCUMENTED:
        slot = next((e for e in connection.environments if e.id == values.get("environment_id")), None)
        if slot is None:
            errors.append("choose one of this connection's executor slots")
        else:
            for name, declared in (("model", slot.declared_model), ("effort", slot.declared_effort)):
                if values.get(name) not in (None, declared):
                    errors.append(f"slot {slot.display_name!r} runs {declared!r}; {name} cannot be changed per task")
            owner_declared = True
            notes.append("model and effort are owner-declared for this slot, not provider-confirmed")
    else:
        if values.get("model") is not None and d.cell(Cap.SET_MODEL_ON_START).support in NOT_ACTIONABLE:
            errors.append("this provider cannot set a model per task")
        if values.get("effort") is not None and d.cell(Cap.SET_EFFORT_ON_START).support in NOT_ACTIONABLE:
            errors.append("this provider cannot set an effort per task")

    if values.get("model") is not None and not errors and not owner_declared:
        allow_unverified = mode is not Mode.AUTOMATIC or policy.allow_manual_models_in_auto
        try:
            catalogs[connection.id].resolve(values["model"], values.get("effort"), allow_unverified=allow_unverified)
        except ModelUnavailable as exc:
            errors.append(f"{exc}. Available: {', '.join(exc.alternatives) or 'none'}")
        except CatalogError as exc:
            errors.append(str(exc))
    if errors:
        return errors, None
    approval = required_approval(policy, profile.approval if profile else "per_plan")
    return [], ApprovedTask(task.task_id, values, provenance, approval, continuation, tuple(notes))


def validate_plan(tasks, *, mode, base_layers, profiles, policy, connections, catalogs, conversations):
    """All tasks must validate. Returns approved tasks or raises PlanRejected with every problem."""
    approved, failures = [], {}
    for task in tasks:
        problems, result = _one(task, mode=mode, base_layers=base_layers, profiles=profiles, policy=policy,
                                connections=connections, catalogs=catalogs, conversations=conversations)
        if problems:
            failures[task.task_id] = problems
        else:
            approved.append(result)
    if failures:
        raise PlanRejected(failures)
    return approved


def plan_digest(approved):
    """Binds exactly what the owner reviewed. Any override changes it and approval must be repeated."""
    body = [{"task": t.task_id, "values": t.values, "approval": int(t.approval), "continuation": t.continuation}
            for t in approved]
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
