"""Automatic routing inside owner constraints. It proposes. It never approves, substitutes or exceeds policy."""

from dataclasses import dataclass

from .capabilities import Cap, Support, descriptor
from .catalog import Availability, CatalogError, Source
from .config import AUTO, Approval, PolicyViolation, OwnerPolicy, required_approval
from .connections import AuthStatus, Role


@dataclass(frozen=True)
class Candidate:
    connection_id: str
    provider: str
    model: str
    effort: str | None
    environment_id: str | None = None


@dataclass(frozen=True)
class Refusal:
    candidate: str
    reason: str


@dataclass(frozen=True)
class RoutingDecision:
    selected: Candidate | None
    fallback_used: bool
    needs_owner_confirmation: bool
    approval: Approval
    refusals: tuple


def _reasons(candidate, *, profile, policy, catalog, connection, repository_id, running, mode):
    """Every reason this candidate is unusable. Empty means usable."""
    problems = []
    if connection.role not in (Role.WORKER, Role.BOTH):
        problems.append("connection is not a worker connection")
    if connection.auth_status is not AuthStatus.VERIFIED:
        problems.append(f"connection is {connection.auth_status.value}")
    if repository_id not in policy.allowed_repositories:
        problems.append("repository outside the owner policy")
    if connection.repositories and repository_id not in connection.repositories:
        problems.append("repository not reachable from this connection")
    if policy.allowed_providers is not None and candidate.provider not in policy.allowed_providers:
        problems.append("provider outside the owner policy")
    if policy.allowed_models is not None and candidate.model not in policy.allowed_models:
        problems.append("model outside the owner policy")
    if candidate.effort is not None and policy.allowed_efforts is not None \
            and candidate.effort not in policy.allowed_efforts:
        problems.append("effort outside the owner policy")
    if running >= profile.max_concurrency:
        problems.append("profile concurrency limit reached")
    d = descriptor(candidate.provider)
    if d.policy_disabled:
        problems.append(f"provider disabled by policy: {d.policy_disabled}")
    if candidate.effort is not None and d.cell(Cap.SET_EFFORT_ON_START).support in {Support.UNSUPPORTED, Support.UNKNOWN}:
        problems.append("provider cannot take an effort per task")
    entry = catalog.get(candidate.model)
    if entry is None:
        problems.append("model not in the catalog")
    else:
        if entry.availability is Availability.UNAVAILABLE:
            problems.append("model unavailable")
        if entry.availability is Availability.UNVERIFIED and not policy_allows_unverified(policy, mode):
            problems.append("model unverified")
        if entry.source is Source.MANUAL and mode == "automatic" and not policy.allow_manual_models_in_auto:
            problems.append("manual models are not allowed in automatic mode")
        if candidate.effort is not None and entry.efforts and candidate.effort not in entry.efforts:
            problems.append("effort unsupported by the model")
        if candidate.effort is not None and not entry.efforts:
            problems.append("model exposes no effort")
    return problems


def policy_allows_unverified(policy, mode):
    return mode != "automatic" or policy.allow_manual_models_in_auto


def route(profile, policy: OwnerPolicy, connections, catalogs, *, repository_id, running=0, mode="automatic"):
    """Deterministic. Candidates are tried in connection order, then catalog order, then the profile's fallbacks."""
    refusals = []
    approval = required_approval(policy, profile.approval)

    def attempt(candidate):
        connection = connections[candidate.connection_id]
        problems = _reasons(candidate, profile=profile, policy=policy, catalog=catalogs[candidate.connection_id],
                            connection=connection, repository_id=repository_id, running=running, mode=mode)
        for problem in problems:
            refusals.append(Refusal(f"{candidate.provider}:{candidate.model}", problem))
        return not problems

    primary = []
    for connection_id, connection in connections.items():
        if profile.provider not in (AUTO, connection.provider):
            continue
        if profile.model == AUTO:
            models = [entry.id for entry in catalogs[connection_id]]
        else:
            models = [profile.model]
        for model in models:
            primary.append(Candidate(connection_id, connection.provider, model, profile.effort,
                                     profile.environment))
    for candidate in primary:
        if attempt(candidate):
            return RoutingDecision(candidate, False, False, approval, tuple(refusals))
    for fallback in profile.fallbacks:
        for connection_id, connection in connections.items():
            if connection.provider != fallback.provider:
                continue
            candidate = Candidate(connection_id, connection.provider, fallback.model, fallback.effort,
                                  profile.environment)
            if attempt(candidate):
                confirm = fallback.needs_confirmation or policy.fallback_requires_confirmation
                return RoutingDecision(candidate, True, confirm, approval, tuple(refusals))
    return RoutingDecision(None, False, False, approval, tuple(refusals))
