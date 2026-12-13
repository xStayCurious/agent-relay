"""Connection profiles. They describe an account on the relay host and never hold a credential."""

import re
import uuid
from dataclasses import dataclass, field, replace
from enum import Enum

from .capabilities import Cap, control_state, descriptor
from .config import ConfigError
from .text import clean_text

SECRET_KEY = re.compile(r"(token|secret|passw|api[_-]?key|credential|cookie|bearer|auth[_-]?json|private[_-]?key"
                        r"|session[_-]?key|access[_-]?key)", re.I)


class ConnectionError_(ConfigError):
    pass


class Role(str, Enum):
    MANAGER = "manager"
    WORKER = "worker"
    BOTH = "both"


class AuthStatus(str, Enum):
    NOT_CONFIGURED = "not_configured"
    NEEDS_LOGIN = "needs_login"
    VERIFIED = "verified"
    EXPIRED = "expired"
    UNKNOWN = "unknown"


SIGN_IN_HELP = {
    "codex_cloud": "On the relay host, as the Codex role user, run the official `codex login --device-auth` flow. "
                   "Nothing is entered in this app.",
    "claude_trigger": "Sign in at claude.ai and create the scheduled task there. AgentRelay holds no Claude login.",
    "claude_followup": "Requires an owner decision: an isolated role on the relay host would run the official "
                       "`claude auth login`. Nothing is entered in this app.",
}


def reject_secret_fields(mapping):
    """Defense in depth for anything that parses or serializes a profile."""
    for key in mapping:
        if SECRET_KEY.search(str(key)):
            raise ConnectionError_(f"Field {key!r} looks like a credential. Connection profiles never hold secrets.")


@dataclass(frozen=True)
class Environment:
    id: str
    display_name: str
    declared_model: str | None = None  # owner-declared executor slots only
    declared_effort: str | None = None


@dataclass(frozen=True)
class ConnectionProfile:
    id: str
    display_name: str
    provider: str
    role: Role = Role.WORKER
    relay: str = "default"
    auth_method: str = "official_cli_login"
    auth_status: AuthStatus = AuthStatus.NOT_CONFIGURED
    identity: str | None = None
    environments: tuple = ()
    repositories: tuple = ()  # numeric IDs reachable by AgentRelay's own GitHub Apps
    default_model: str | None = None
    default_effort: str | None = None
    default_permissions: str = "read_only"
    last_connected_at: float | None = None

    def __post_init__(self):
        descriptor(self.provider)
        object.__setattr__(self, "display_name", clean_text(self.display_name, 80))
        if not self.display_name:
            raise ConnectionError_("A display name is required")
        if self.identity is not None:
            object.__setattr__(self, "identity", clean_text(self.identity, 120))

    def feature_view(self, gates_cleared=frozenset()):
        """Supported, unsupported and unverified features, straight from the capability descriptor."""
        d = descriptor(self.provider)
        return {cap: control_state(d, cap, gates_cleared=gates_cleared) for cap in Cap}

    def sign_in_help(self):
        return SIGN_IN_HELP.get(self.provider, "Use the provider's official sign-in on the relay host.")


def new_connection(provider, display_name, role=Role.WORKER, **fields):
    reject_secret_fields(fields)
    return ConnectionProfile(str(uuid.uuid4()), display_name, provider, role, **fields)


def from_dict(data):
    reject_secret_fields(data)
    data = dict(data)
    data["role"] = Role(data.get("role", "worker"))
    data["auth_status"] = AuthStatus(data.get("auth_status", "not_configured"))
    data["environments"] = tuple(Environment(**e) for e in data.get("environments", ()))
    data["repositories"] = tuple(data.get("repositories", ()))
    return ConnectionProfile(**data)


def require_usable(connection, role):
    """A manager connection never dispatches workers, and an unverified login never dispatches anything."""
    if connection.role not in (role, Role.BOTH):
        raise ConnectionError_(f"Connection {connection.display_name!r} is a {connection.role.value} connection")
    if connection.auth_status is not AuthStatus.VERIFIED:
        raise ConnectionError_(f"Connection {connection.display_name!r} is {connection.auth_status.value}")
