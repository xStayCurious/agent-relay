"""Provider-side conversations: import, selection guards, staleness and honest continuation."""

import re
import uuid
from dataclasses import dataclass, replace
from enum import Enum
from urllib.parse import urlsplit

from .capabilities import Cap, Support, control_state, descriptor
from .config import ConfigError
from .text import clean_text


class ConversationError(ConfigError):
    pass


class ImportRejected(ConversationError):
    pass


class Blocked(ConversationError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class State(str, Enum):
    UNVERIFIED = "unverified"
    ACTIVE = "active"
    STALE = "stale"
    ARCHIVED = "archived"
    EXPIRED = "expired"
    INACCESSIBLE = "inaccessible"
    DELETED = "deleted"


SENDABLE = {State.ACTIVE, State.UNVERIFIED}
CLAUDE_ID = re.compile(r"(?:session|cse)_[A-Za-z0-9]{8,120}")
UUID_TEXT = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def parse_claude_reference(text):
    """Documented forms only: a bare ``session_…``/``cse_…`` ID or ``claude.ai/code/<id>``, scheme optional."""
    text = (text or "").strip()
    if CLAUDE_ID.fullmatch(text):
        return text
    candidate = text if "://" in text else "https://" + text
    try:
        parts = urlsplit(candidate)
        port = parts.port
    except ValueError:
        raise ImportRejected("Not a Claude session identifier or claude.ai/code URL") from None
    segments = [s for s in parts.path.split("/") if s]
    if ("://" in text and parts.scheme != "https") or parts.hostname != "claude.ai" or port is not None \
            or parts.username or parts.password or len(segments) != 2 or segments[0] != "code" \
            or not CLAUDE_ID.fullmatch(segments[1]):
        raise ImportRejected("Not a Claude session identifier or claude.ai/code URL")
    return segments[1]


def parse_codex_reference(text):
    """The Codex cloud CLI resumes by thread UUID only. URL formats are undocumented, so they are refused."""
    text = (text or "").strip()
    if not UUID_TEXT.fullmatch(text):
        raise ImportRejected("Paste the Codex thread UUID. Thread URLs, names and --last are not supported "
                             "by the cloud CLI.")
    return str(uuid.UUID(text))


PARSERS = {"claude_followup": parse_claude_reference, "codex_cloud": parse_codex_reference}


@dataclass(frozen=True)
class Conversation:
    id: str
    provider: str
    connection_id: str
    project_id: str | None
    external_ref: str | None
    origin: str  # dispatched, imported, discovered
    state: State = State.UNVERIFIED
    title: str = ""
    folder: str = ""
    tags: tuple = ()
    last_verified_at: float | None = None


def import_conversation(provider, text, connection_id, *, project_id=None, title=""):
    """Parse only. No provider call. Always unverified, and unbound unless the owner names a project."""
    parser = PARSERS.get(provider)
    if parser is None or descriptor(provider).cell(Cap.IMPORT_BY_ID).support in {Support.UNSUPPORTED}:
        raise ImportRejected(f"{descriptor(provider).display_name} does not support importing conversations")
    ref = parser(text)
    return Conversation(str(uuid.uuid4()), provider, connection_id, project_id, ref, "imported",
                        State.UNVERIFIED, clean_text(title or "Imported conversation", 80))


def bind_project(conversation, project_id):
    if conversation.project_id not in (None, project_id):
        raise Blocked("rebind", "A conversation cannot be moved between projects")
    return replace(conversation, project_id=project_id)


def rename(conversation, title):
    return replace(conversation, title=clean_text(title, 80))


def organize(conversation, *, folder=None, tags=None):
    """Local organization only. Nothing here touches the provider."""
    return replace(conversation, folder=clean_text(folder, 40) if folder is not None else conversation.folder,
                   tags=tuple(clean_text(t, 24) for t in tags) if tags is not None else conversation.tags)


def check_selectable(conversation, *, project_id, connection_id):
    """Return warnings, or raise Blocked with a code the UI can show."""
    if conversation.project_id is None:
        raise Blocked("unbound", "Bind this conversation to a project before using it")
    if conversation.project_id != project_id:
        raise Blocked("cross_project", "This conversation belongs to a different project")
    if conversation.connection_id != connection_id:
        raise Blocked("other_connection", "This conversation belongs to a different connection")
    if conversation.external_ref is None:
        raise Blocked("no_reference", "No provider reference is known for this conversation")
    if conversation.state not in SENDABLE:
        raise Blocked(conversation.state.value, f"The conversation is {conversation.state.value}")
    return ["Not yet verified with the provider"] if conversation.state is State.UNVERIFIED else []


@dataclass(frozen=True)
class Classification:
    kind: str  # state_change, transient, busy, policy, ambiguous
    new_state: State | None = None
    detail: str = ""


def classify_send_error(provider, message):
    """Map documented provider errors to a state change. Anything unrecognised stays ambiguous: never retry blindly."""
    text = message or ""
    if provider == "claude_followup":
        if re.search(r"is archived and cannot accept new messages", text):
            return Classification("state_change", State.ARCHIVED, "Archived in claude.ai")
        if re.search(r"Session not found", text):
            # Deleted, wrong ID and no access look identical, so never claim DELETED.
            return Classification("state_change", State.INACCESSIBLE, "Not found or no access")
        if re.search(r"disabled by your organization's policy|aren't available with|Attaching to an existing", text):
            return Classification("policy", None, "Provider or organization policy blocks sending")
        if re.search(r"Couldn't verify your organization's policy|Check your network", text):
            return Classification("transient", None, "Policy check failed. Retry after checking the connection.")
    if provider == "codex_cloud":
        if "already has an active turn" in text:
            return Classification("busy", None, "A turn is running. Wait, then retry.")
        if "before retrying submission" in text:
            return Classification("ambiguous", None, "Check the thread before retrying")
    return Classification("ambiguous", None, "Unrecognised error. Reconcile before retrying.")


class Continuation(str, Enum):
    PROVIDER_RESUME = "provider_resume"
    RECONSTRUCTED = "reconstructed"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class ContinuationPlan:
    kind: Continuation
    label: str
    requires_owner_ack: bool


def plan_continuation(conversation, want):
    """``want`` is continue, branch or new. Distinguishes true continuation from rebuilding context."""
    d = descriptor(conversation.provider)
    if want == "continue":
        state = control_state(d, Cap.FOLLOW_UP, gates_cleared=frozenset(d.gates))
        if state.support in {Support.UNSUPPORTED, Support.UNKNOWN}:
            return ContinuationPlan(Continuation.UNAVAILABLE, state.reason or "Not supported", False)
        return ContinuationPlan(Continuation.PROVIDER_RESUME, "Continues the provider's own thread", False)
    if want == "branch":
        if d.cell(Cap.BRANCH).support in {Support.UNSUPPORTED, Support.UNKNOWN}:
            return ContinuationPlan(Continuation.RECONSTRUCTED,
                                    "Branching is not supported. A new conversation would be seeded from "
                                    "AgentRelay's records, not the provider's context.", True)
        return ContinuationPlan(Continuation.PROVIDER_RESUME, "Provider-side branch", False)
    if want == "new":
        return ContinuationPlan(Continuation.RECONSTRUCTED, "A new conversation with no provider context", False)
    raise ConversationError("want must be continue, branch or new")
