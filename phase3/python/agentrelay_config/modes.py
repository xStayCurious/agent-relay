"""Execution modes and chats. A chat is the owner's thread in the app, not a provider conversation."""

from dataclasses import dataclass, replace
from enum import Enum


class Mode(str, Enum):
    AUTOMATIC = "automatic"
    MANUAL = "manual"
    DIRECT = "direct"
    EXISTING = "existing"


@dataclass(frozen=True)
class Chat:
    id: str
    project_id: str
    mode: Mode = Mode.AUTOMATIC
    profile_id: str | None = None
    connection_id: str | None = None
    model: str | None = None
    effort: str | None = None
    conversation_id: str | None = None


# What each mode lets the owner pick directly. Anything else is cleared on a switch, with a notice.
PICKS = {
    Mode.AUTOMATIC: {"profile_id"},
    Mode.MANUAL: {"profile_id"},  # per-task picks live on the plan, not on the chat
    Mode.DIRECT: {"profile_id", "connection_id", "model", "effort"},
    Mode.EXISTING: {"conversation_id", "effort"},
}
LABELS = {"profile_id": "agent profile", "connection_id": "connection", "model": "model", "effort": "effort",
          "conversation_id": "conversation"}


def switch_mode(chat, mode):
    """Keeps the chat and the project. Clears selections the new mode cannot honor and reports each one."""
    mode = Mode(mode)
    notices, changes = [], {}
    for name in LABELS:
        if getattr(chat, name) is not None and name not in PICKS[mode]:
            changes[name] = None
            notices.append(f"Cleared {LABELS[name]}: not chosen directly in {mode.value} mode")
    return replace(chat, mode=mode, **changes), notices


def blocking_issues(chat):
    """What stops the composer from sending in the current mode."""
    issues = []
    if chat.mode is Mode.DIRECT:
        if chat.connection_id is None:
            issues.append("Choose a connection")
        if chat.model is None:
            issues.append("Choose a model")
    if chat.mode is Mode.EXISTING and chat.conversation_id is None:
        issues.append("Choose a conversation")
    return issues
