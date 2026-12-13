"""Provider capability descriptors. Every cell carries its evidence class. See docs/phase3/capabilities.md."""

from dataclasses import dataclass, field
from enum import Enum


class Support(str, Enum):
    DOCUMENTED = "documented"
    LOCALLY_VERIFIED = "locally_verified"
    LIVE_VERIFIED = "live_verified"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"


AVAILABLE = {Support.DOCUMENTED, Support.LOCALLY_VERIFIED, Support.LIVE_VERIFIED}


class Cap(str, Enum):
    AUTH_STATUS = "auth_status"
    ACCOUNT_IDENTITY = "account_identity"
    DISCOVER_MODELS = "discover_models"
    DISCOVER_ENVIRONMENTS = "discover_environments"
    LIST_CONVERSATIONS = "list_conversations"
    IMPORT_BY_ID = "import_by_id"
    IMPORT_BY_URL = "import_by_url"
    SET_MODEL_ON_START = "set_model_on_start"
    SET_EFFORT_ON_START = "set_effort_on_start"
    CHANGE_MODEL_ON_FOLLOW_UP = "change_model_on_follow_up"
    FOLLOW_UP = "follow_up"
    BRANCH = "branch"
    INSPECT_CONVERSATION = "inspect_conversation"
    OPEN_IN_PROVIDER = "open_in_provider"
    CONFIRM_EFFECTIVE_CONFIG = "confirm_effective_config"
    CANCEL = "cancel"
    EXECUTOR_SLOTS = "executor_slots"


@dataclass(frozen=True)
class Cell:
    support: Support
    note: str = ""


@dataclass(frozen=True)
class ProviderDescriptor:
    kind: str
    display_name: str
    cells: dict
    relay_login_required: bool = False
    policy_disabled: str = ""  # non-empty: disabled by project policy, with the reason
    gates: tuple = ()  # named gates that must be cleared before any live use

    def cell(self, cap):
        return self.cells.get(cap, Cell(Support.UNKNOWN, "Not researched"))


@dataclass(frozen=True)
class ControlState:
    enabled: bool
    support: Support
    reason: str = ""


def control_state(descriptor, cap, *, gates_cleared=frozenset()):
    """What the UI may offer. A control the provider cannot honor is disabled with its class and reason."""
    cell = descriptor.cell(cap)
    if descriptor.policy_disabled:
        return ControlState(False, cell.support, f"Disabled by policy: {descriptor.policy_disabled}")
    if cell.support not in AVAILABLE:
        return ControlState(False, cell.support, cell.note or f"{cell.support.value}")
    missing = [gate for gate in descriptor.gates if gate not in gates_cleared]
    if missing:
        return ControlState(False, cell.support, "Gated: " + ", ".join(missing))
    return ControlState(True, cell.support, cell.note)


D, L, U, X = Support.DOCUMENTED, Support.LOCALLY_VERIFIED, Support.UNSUPPORTED, Support.UNKNOWN


def _cells(**values):
    return {Cap(name): value for name, value in values.items()}


PROVIDERS = {
    "codex_cloud": ProviderDescriptor(
        "codex_cloud", "Codex Cloud (official CLI)",
        _cells(
            auth_status=Cell(L, "login status"),
            account_identity=Cell(X),
            discover_models=Cell(X, "Only a bundled, non-account catalog is visible offline"),
            discover_environments=Cell(X, "No CLI listing; enter the environment ID manually"),
            list_conversations=Cell(X),
            import_by_id=Cell(L, "Thread UUID only"),
            import_by_url=Cell(X, "URL format undocumented; paste the thread UUID"),
            set_model_on_start=Cell(L, "Applied at thread creation only"),
            set_effort_on_start=Cell(U, "The cloud CLI passes no reasoning effort"),
            change_model_on_follow_up=Cell(U, "Cloud resume ignores a model override"),
            follow_up=Cell(L, "Resume by thread UUID; fails while a turn is active"),
            branch=Cell(U, "Cloud exec rejects fork"),
            inspect_conversation=Cell(X),
            open_in_provider=Cell(X),
            confirm_effective_config=Cell(X, "exec --json prints only the thread ID"),
            cancel=Cell(L, "Interrupt only while connected"),
            executor_slots=Cell(U),
        ),
        gates=("terms_clearance", "isolated_role", "owner_approved_pilot"),
    ),
    "claude_trigger": ProviderDescriptor(
        "claude_trigger", "Claude Cloud (GitHub trigger)",
        _cells(
            auth_status=Cell(X, "No relay-visible signal"),
            account_identity=Cell(X),
            discover_models=Cell(U, "Model is fixed on the owner's scheduled task"),
            discover_environments=Cell(U, "Declare executor slots manually"),
            list_conversations=Cell(U, "Sessions are not returned to AgentRelay"),
            import_by_id=Cell(U, "Not applicable to new automated sessions"),
            import_by_url=Cell(U),
            set_model_on_start=Cell(U, "Per scheduled task; pick an executor slot"),
            set_effort_on_start=Cell(U, "Per scheduled task; pick an executor slot"),
            change_model_on_follow_up=Cell(U),
            follow_up=Cell(U, "Every event starts a new session"),
            branch=Cell(U),
            inspect_conversation=Cell(U),
            open_in_provider=Cell(U, "No session handle"),
            confirm_effective_config=Cell(U, "Slot values are owner-declared"),
            cancel=Cell(U),
            executor_slots=Cell(D, "One scheduled task per model and effort"),
        ),
        gates=("terms_clearance", "scoped_apps", "owner_approved_pilot"),
    ),
    "claude_followup": ProviderDescriptor(
        "claude_followup", "Claude Cloud follow-up (official CLI)",
        _cells(
            auth_status=Cell(D, "claude auth status"),
            account_identity=Cell(X),
            discover_models=Cell(U, "Interactive picker only; the models API needs an API key"),
            discover_environments=Cell(X),
            list_conversations=Cell(U, "Interactive picker and claude.ai only"),
            import_by_id=Cell(D, "session_ or cse_ identifier"),
            import_by_url=Cell(D, "claude.ai/code/<id>"),
            set_model_on_start=Cell(U, "Existing sessions only"),
            set_effort_on_start=Cell(U, "Existing sessions only"),
            change_model_on_follow_up=Cell(X, "The CLI only queues a message"),
            follow_up=Cell(D, "Queues one message, no reply returned"),
            branch=Cell(U, "--fork-session cannot fork a cloud session"),
            inspect_conversation=Cell(U, "A send is the only probe"),
            open_in_provider=Cell(D, "https://claude.ai/code/<id>"),
            confirm_effective_config=Cell(X),
            cancel=Cell(U),
            executor_slots=Cell(U),
        ),
        relay_login_required=True,
        gates=("terms_clearance", "isolated_role", "relay_host_claude_login_decision"),
    ),
    "codex_local": ProviderDescriptor(
        "codex_local", "Codex local session (relay host)",
        _cells(
            auth_status=Cell(L), account_identity=Cell(L, "account/read in app-server schema"),
            discover_models=Cell(L, "model/list in app-server schema"),
            discover_environments=Cell(U), list_conversations=Cell(L, "thread/list"),
            import_by_id=Cell(L), import_by_url=Cell(U),
            set_model_on_start=Cell(L), set_effort_on_start=Cell(L),
            change_model_on_follow_up=Cell(L), follow_up=Cell(L), branch=Cell(L, "thread/fork"),
            inspect_conversation=Cell(L, "thread/read"), open_in_provider=Cell(U),
            confirm_effective_config=Cell(L, "Thread start response"), cancel=Cell(L),
            executor_slots=Cell(U),
        ),
        policy_disabled="model-driven code on the relay host is out of the Phase 2A security model",
        relay_login_required=True,
    ),
    "claude_local": ProviderDescriptor(
        "claude_local", "Claude local session (relay host)",
        _cells(
            auth_status=Cell(D), account_identity=Cell(X), discover_models=Cell(U),
            discover_environments=Cell(U), list_conversations=Cell(D, "claude --resume picker"),
            import_by_id=Cell(D), import_by_url=Cell(U),
            set_model_on_start=Cell(D, "--model"), set_effort_on_start=Cell(D, "--effort"),
            change_model_on_follow_up=Cell(D), follow_up=Cell(D), branch=Cell(D, "--fork-session"),
            inspect_conversation=Cell(X), open_in_provider=Cell(U),
            confirm_effective_config=Cell(X), cancel=Cell(U), executor_slots=Cell(U),
        ),
        policy_disabled="model-driven code on the relay host is out of the Phase 2A security model",
        relay_login_required=True,
    ),
}


def descriptor(kind):
    try:
        return PROVIDERS[kind]
    except KeyError:
        raise ValueError(f"Unknown provider {kind!r}") from None
