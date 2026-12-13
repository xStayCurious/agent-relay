"""Configuration layers, owner policy and requested versus effective configuration."""

from dataclasses import dataclass, field
from enum import Enum

LAYERS = ("account", "project", "profile", "session", "task")  # lowest to highest priority
FIELDS = ("connection_id", "provider", "model", "effort", "environment_id", "conversation_id", "permissions")
PERMISSIONS = ("read_only", "propose_changes", "write_branch")  # ascending
AUTO = "auto"


class ConfigError(ValueError):
    pass


class PolicyViolation(ConfigError):
    def __init__(self, field_name, layer, message):
        super().__init__(f"{field_name} (set by {layer}): {message}")
        self.field = field_name
        self.layer = layer


class Approval(int, Enum):
    NONE = 0
    PER_PLAN = 1
    PER_TASK = 2


@dataclass(frozen=True)
class Resolved:
    values: dict
    provenance: dict

    def get(self, name):
        return self.values.get(name)


def resolve(layers):
    """Per-field, later layers win. ``None`` means unset. Provenance names the layer that supplied each field."""
    unknown_layers = set(layers) - set(LAYERS)
    if unknown_layers:
        raise ConfigError(f"Unknown layer {sorted(unknown_layers)[0]!r}")
    values, provenance = {}, {}
    for name in LAYERS:
        for key, value in (layers.get(name) or {}).items():
            if key not in FIELDS:
                raise ConfigError(f"Unknown configuration field {key!r} in layer {name!r}")
            if value is not None:
                values[key], provenance[key] = value, name
    return Resolved(values, provenance)


@dataclass(frozen=True)
class OwnerPolicy:
    allowed_providers: frozenset | None = None
    allowed_models: frozenset | None = None
    allowed_efforts: frozenset | None = None
    allow_manual_models_in_auto: bool = False
    allowed_repositories: frozenset = frozenset()
    permission_ceiling: str = "propose_changes"
    approval_floor: Approval = Approval.PER_PLAN
    fallback_requires_confirmation: bool = True

    def __post_init__(self):
        if self.permission_ceiling not in PERMISSIONS:
            raise ConfigError("Invalid permission ceiling")


def enforce(resolved, policy, *, repository_id):
    """Policy filters the resolved configuration. Nothing overrides it, including automatic routing."""
    values, provenance = resolved.values, resolved.provenance

    def check(name, allowed):
        value = values.get(name)
        if value not in (None, AUTO) and allowed is not None and value not in allowed:
            raise PolicyViolation(name, provenance[name], f"{value!r} is outside the owner policy")

    check("provider", policy.allowed_providers)
    check("model", policy.allowed_models)
    check("effort", policy.allowed_efforts)
    if repository_id not in policy.allowed_repositories:
        raise PolicyViolation("repository", "project", f"repository {repository_id} is not authorized")
    permission = values.get("permissions")
    if permission is not None:
        if permission not in PERMISSIONS:
            raise PolicyViolation("permissions", provenance["permissions"], "unknown permission set")
        if PERMISSIONS.index(permission) > PERMISSIONS.index(policy.permission_ceiling):
            raise PolicyViolation("permissions", provenance["permissions"], "exceeds the owner's ceiling")


def required_approval(policy, profile_approval):
    """The stricter of the owner floor and the profile's own requirement."""
    return max(policy.approval_floor, Approval[profile_approval.upper()] if isinstance(profile_approval, str)
               else profile_approval)


class Confirmation(str, Enum):
    CONFIRMED = "confirmed"
    UNCONFIRMED = "unconfirmed"
    MISMATCH = "mismatch"


@dataclass(frozen=True)
class FieldStatus:
    requested: object
    effective: object
    status: Confirmation


@dataclass(frozen=True)
class EffectiveConfig:
    source: str  # provider_response, owner_declared or none
    fields: dict = field(default_factory=dict)


def compare(requested, confirmed, source="provider_response"):
    """Only what the provider confirmed counts. Missing means unconfirmed, a different value means mismatch.

    ``owner_declared`` values (for example a Claude executor slot) can never be marked confirmed."""
    result = {}
    for name in ("model", "effort", "environment_id"):
        asked = requested.values.get(name)
        got = None if confirmed is None else confirmed.get(name)
        if asked in (None, AUTO):
            continue
        if got is None or source == "none":
            status = Confirmation.UNCONFIRMED
        elif got != asked:
            status = Confirmation.MISMATCH
        else:
            status = Confirmation.UNCONFIRMED if source == "owner_declared" else Confirmation.CONFIRMED
        result[name] = FieldStatus(asked, got, status)
    return EffectiveConfig(source, result)
