import pytest

from agentrelay_config.config import AUTO
from agentrelay_config.connections import (AuthStatus, ConnectionError_, Role, from_dict, new_connection,
                                           reject_secret_fields, require_usable)
from agentrelay_config.profiles import Fallback, ProfileError, ProfileStore, example_profiles
from agentrelay_config.capabilities import Cap, Support


def test_example_profiles_are_ordinary_automatic_copies_with_no_baked_in_model():
    store = ProfileStore()
    for fields in example_profiles():
        profile = store.create(**fields)
        assert profile.provider == AUTO and profile.model == AUTO
    names = {p.name for p in store.list()}
    assert {"Lead engineer", "Independent security reviewer", "Quick bug fixer"} <= names
    assert len(names) == 6


def test_profile_lifecycle_create_edit_duplicate_disable_delete():
    store = ProfileStore()
    original = store.create(name="Reviewer", instructions="Review only", permissions="read_only")
    edited = store.edit(original.id, description="Careful", max_concurrency=2)
    assert edited.max_concurrency == 2 and original.max_concurrency == 1  # frozen originals
    copy = store.duplicate(original.id, "Reviewer copy")
    assert copy.id != original.id and copy.instructions == "Review only" and copy.permissions == "read_only"
    assert store.set_enabled(copy.id, False).enabled is False
    assert [p.name for p in store.list(enabled_only=True)] == ["Reviewer"]
    store.delete(copy.id)
    with pytest.raises(ProfileError):
        store.get(copy.id)


@pytest.mark.parametrize("fields", [
    {"name": ""}, {"name": "x" * 81}, {"name": "bad‮name"}, {"name": "ok", "max_concurrency": 0},
    {"name": "ok", "max_concurrency": 99}, {"name": "ok", "timeout_seconds": 5}, {"name": "ok", "permissions": "root"},
    {"name": "ok", "approval": "none"}, {"name": "ok", "conversation_policy": "whenever"},
    {"name": "ok", "repository_scope": ("owner/repo",)}, {"name": "ok", "repository_scope": (True,)},
    {"name": "ok", "role": "admin"}, {"name": "ok", "instructions": "x" * 9000},
    {"name": "ok", "fallbacks": (Fallback("codex_cloud", AUTO),)},
])
def test_profile_validation(fields):
    with pytest.raises(ProfileError):
        ProfileStore().create(**fields)


def test_profile_names_are_unique_ignoring_case():
    store = ProfileStore()
    store.create(name="Lead engineer")
    with pytest.raises(ProfileError):
        store.create(name="LEAD ENGINEER")


def test_connection_profiles_hold_no_credentials():
    for key in ("api_key", "token", "access_token", "client_secret", "password", "Authorization_Bearer",
                "session_key", "auth_json", "cookie", "private_key"):
        with pytest.raises(ConnectionError_):
            from_dict({"id": "c", "display_name": "x", "provider": "codex_cloud", key: "value"})
        with pytest.raises(ConnectionError_):
            new_connection("codex_cloud", "x", **{key: "value"})
    import dataclasses
    from agentrelay_config.connections import ConnectionProfile
    fields = {f.name for f in dataclasses.fields(ConnectionProfile)}
    reject_secret_fields(fields)  # no field of the profile itself looks like a credential


def test_sign_in_help_points_to_official_flows_and_never_asks_for_a_secret():
    for provider in ("codex_cloud", "claude_trigger", "claude_followup"):
        text = new_connection(provider, "c").sign_in_help().lower()
        assert "nothing is entered in this app" in text or "holds no claude login" in text
        assert "paste" not in text and "enter your" not in text


def test_manager_and_worker_connections_are_separate_and_auth_must_be_verified():
    manager = new_connection("codex_cloud", "Manager", Role.MANAGER, auth_status=AuthStatus.VERIFIED)
    worker = new_connection("codex_cloud", "Worker", Role.WORKER, auth_status=AuthStatus.VERIFIED)
    both = new_connection("codex_cloud", "Both", Role.BOTH, auth_status=AuthStatus.VERIFIED)
    require_usable(worker, "worker")
    require_usable(both, "worker")
    require_usable(both, "manager")
    with pytest.raises(ConnectionError_):
        require_usable(manager, "worker")
    for status in (AuthStatus.NEEDS_LOGIN, AuthStatus.EXPIRED, AuthStatus.UNKNOWN, AuthStatus.NOT_CONFIGURED):
        with pytest.raises(ConnectionError_):
            require_usable(new_connection("codex_cloud", "w", auth_status=status), "worker")


def test_feature_view_surfaces_unsupported_and_unknown_instead_of_hiding_them():
    view = new_connection("codex_cloud", "c").feature_view()
    assert view[Cap.SET_EFFORT_ON_START].support is Support.UNSUPPORTED and not view[Cap.SET_EFFORT_ON_START].enabled
    assert view[Cap.DISCOVER_ENVIRONMENTS].support is Support.UNKNOWN
    assert len(view) == len(Cap)


def test_display_names_are_sanitised():
    assert new_connection("codex_cloud", "Work‮ laptop\n").display_name == "Work laptop"
    with pytest.raises(ConnectionError_):
        new_connection("codex_cloud", "​‮")
