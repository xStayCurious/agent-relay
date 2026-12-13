import pytest

from agentrelay_config.capabilities import Cap
from agentrelay_config.conversations import (Blocked, Continuation, Conversation, ImportRejected, State, bind_project,
                                             check_selectable, classify_send_error, import_conversation, organize,
                                             parse_claude_reference, parse_codex_reference, plan_continuation,
                                             rename)
from tests.helpers import fixture

REFS = fixture("references.json")


@pytest.mark.parametrize("text,expected", REFS["claude_ok"])
def test_claude_references_accepted_and_canonicalised(text, expected):
    assert parse_claude_reference(text) == expected


@pytest.mark.parametrize("text", REFS["claude_bad"])
def test_invalid_claude_imports_are_rejected(text):
    with pytest.raises(ImportRejected):
        parse_claude_reference(text)


@pytest.mark.parametrize("text,expected", REFS["codex_ok"])
def test_codex_uuid_accepted_and_lowercased(text, expected):
    assert parse_codex_reference(text) == expected


@pytest.mark.parametrize("text", REFS["codex_bad"])
def test_invalid_codex_imports_are_rejected(text):
    with pytest.raises(ImportRejected):
        parse_codex_reference(text)


def test_codex_url_rejection_explains_why_and_never_guesses_a_format():
    with pytest.raises(ImportRejected, match="thread UUID"):
        parse_codex_reference("https://chatgpt.com/codex/tasks/0198c1d2-3e4f-7a5b-8c6d-9e0f1a2b3c4d")


def test_import_is_parse_only_unverified_and_unbound():
    conv = import_conversation("claude_followup", "https://claude.ai/code/session_01HJKLMNOPQRSTUVWXYZ", "conn-1")
    assert conv.state is State.UNVERIFIED and conv.project_id is None and conv.origin == "imported"
    assert conv.external_ref == "session_01HJKLMNOPQRSTUVWXYZ"


@pytest.mark.parametrize("provider", ["claude_trigger", "codex_local", "claude_local", "made_up"])
def test_providers_without_import_are_refused(provider):
    with pytest.raises(ImportRejected if provider != "made_up" else ValueError):
        import_conversation(provider, "session_01HJKLMNOPQRSTUVWXYZ", "c")


def _conv(**changes):
    base = dict(id="c1", provider="claude_followup", connection_id="conn-1", project_id="proj-a",
                external_ref="session_01HJKLMNOPQRSTUVWXYZ", origin="imported", state=State.ACTIVE)
    base.update(changes)
    return Conversation(**base)


def test_cross_project_and_cross_connection_selection_is_blocked():
    assert check_selectable(_conv(), project_id="proj-a", connection_id="conn-1") == []
    for kwargs, code in (({"project_id": "proj-b"}, "cross_project"), ({"connection_id": "conn-2"}, "other_connection")):
        with pytest.raises(Blocked) as caught:
            check_selectable(_conv(), **{"project_id": "proj-a", "connection_id": "conn-1", **kwargs})
        assert caught.value.code == code


def test_unbound_conversations_must_be_bound_by_the_owner_first_and_cannot_be_moved():
    unbound = _conv(project_id=None)
    with pytest.raises(Blocked) as caught:
        check_selectable(unbound, project_id="proj-a", connection_id="conn-1")
    assert caught.value.code == "unbound"
    bound = bind_project(unbound, "proj-a")
    assert check_selectable(bound, project_id="proj-a", connection_id="conn-1") == []
    with pytest.raises(Blocked):
        bind_project(bound, "proj-b")


@pytest.mark.parametrize("state", [State.ARCHIVED, State.EXPIRED, State.INACCESSIBLE, State.DELETED, State.STALE])
def test_stale_archived_expired_and_deleted_conversations_cannot_receive_instructions(state):
    with pytest.raises(Blocked) as caught:
        check_selectable(_conv(state=state), project_id="proj-a", connection_id="conn-1")
    assert caught.value.code == state.value


def test_unverified_conversations_warn_instead_of_blocking():
    assert check_selectable(_conv(state=State.UNVERIFIED), project_id="proj-a", connection_id="conn-1") == [
        "Not yet verified with the provider"]


def test_conversation_without_a_provider_reference_is_blocked():
    with pytest.raises(Blocked):
        check_selectable(_conv(external_ref=None), project_id="proj-a", connection_id="conn-1")


@pytest.mark.parametrize("provider,message,kind,state", [
    ("claude_followup", "Error: failed to send message to cloud session session_x: cloud session session_x is archived "
     "and cannot accept new messages", "state_change", State.ARCHIVED),
    ("claude_followup", "Error: Session not found: session_x", "state_change", State.INACCESSIBLE),
    ("claude_followup", "Cloud sessions are disabled by your organization's policy. Contact your organization admin "
     "to enable them.", "policy", None),
    ("claude_followup", "Couldn't verify your organization's policy for cloud sessions. Check your network "
     "connection and try again.", "transient", None),
    ("codex_cloud", "remote thread already has an active turn", "busy", None),
    ("codex_cloud", "Check Cloud thread abc (message def) before retrying submission", "ambiguous", None),
    ("codex_cloud", "something nobody documented", "ambiguous", None),
    ("claude_followup", "", "ambiguous", None),
])
def test_stale_session_detection_from_documented_errors(provider, message, kind, state):
    result = classify_send_error(provider, message)
    assert result.kind == kind and result.new_state is state


def test_session_not_found_is_never_reported_as_deleted():
    """Deleted, mistyped and no-access are indistinguishable, so the state must not claim more than is known."""
    assert classify_send_error("claude_followup", "Session not found: x").new_state is State.INACCESSIBLE


def test_ambiguous_errors_never_change_state_and_demand_reconciliation():
    result = classify_send_error("codex_cloud", "Check Cloud thread t (message m) before retrying submission")
    assert result.new_state is None and "before retrying" in result.detail


def test_true_continuation_versus_reconstruction():
    claude, codex = _conv(), _conv(provider="codex_cloud")
    assert plan_continuation(claude, "continue").kind is Continuation.PROVIDER_RESUME
    assert plan_continuation(codex, "continue").kind is Continuation.PROVIDER_RESUME
    new = plan_continuation(codex, "new")
    assert new.kind is Continuation.RECONSTRUCTED and not new.requires_owner_ack
    for conv in (claude, codex):  # cloud branching is unsupported on both, so it is reconstruction and needs consent
        branch = plan_continuation(conv, "branch")
        assert branch.kind is Continuation.RECONSTRUCTED and branch.requires_owner_ack
        assert "not the provider's context" in branch.label
    trigger = _conv(provider="claude_trigger")
    assert plan_continuation(trigger, "continue").kind is Continuation.UNAVAILABLE
    with pytest.raises(Exception):
        plan_continuation(claude, "teleport")


def test_local_organization_never_touches_the_provider_fields():
    conv = rename(organize(_conv(), folder="Sprint 4‮", tags=("auth", "urgent")), "Fix login\nbug")
    assert conv.title == "Fix login bug" and conv.folder == "Sprint 4" and conv.tags == ("auth", "urgent")
    assert conv.external_ref == _conv().external_ref and conv.state is _conv().state
