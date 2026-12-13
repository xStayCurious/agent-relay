import dataclasses
import pytest

from agentrelay_config.catalog import Availability, ModelCatalog, manual_entry
from agentrelay_config.config import AUTO, Approval, OwnerPolicy
from agentrelay_config.connections import AuthStatus, Role, new_connection
from agentrelay_config.conversations import Conversation, State
from agentrelay_config.modes import Mode
from agentrelay_config.plans import PlanRejected, TaskRequest, plan_digest, validate_plan
from agentrelay_config.profiles import AgentProfile
from tests.helpers import POLICY, REPO, claude_connection, codex_connection, entry

PROJECT = "proj-a"


def world(*, models=(entry("m-1", ("low", "high"), "high"), entry("m-2", ("low",), "low")), conversations=()):
    codex, claude = codex_connection(), claude_connection()
    return dict(
        profiles={}, policy=POLICY, connections={codex.id: codex, claude.id: claude},
        catalogs={codex.id: ModelCatalog(models), claude.id: ModelCatalog()},
        conversations={c.id: c for c in conversations}), codex, claude


def check(task_overrides, *, mode=Mode.MANUAL, base=None, profile=None, **kw):
    env, codex, claude = world(**kw)
    conn = {"codex": codex, "claude": claude}
    layers = {"session": {"connection_id": codex.id}, **(base or {})}
    if profile:
        env["profiles"][profile.id] = profile
    overrides = {k: (conn[v[1:]].id if isinstance(v, str) and v.startswith("@") else v) for k, v in task_overrides.items()}
    task = TaskRequest("t1", REPO, PROJECT, profile.id if profile else None, overrides)
    return validate_plan([task], mode=mode, base_layers=layers, **env), env, codex, claude


def rejected(overrides, **kw):
    with pytest.raises(PlanRejected) as caught:
        check(overrides, **kw)
    return " | ".join(caught.value.errors["t1"])


def test_valid_manual_override_records_which_layer_set_each_field():
    approved, *_ = check({"model": "m-1", "effort": None}, base={"account": {"model": "m-2"}}, mode=Mode.MANUAL)
    task = approved[0]
    assert task.values["model"] == "m-1" and task.provenance["model"] == "task"
    assert task.provenance["connection_id"] == "session"


def test_unavailable_model_blocks_approval_and_lists_alternatives_without_applying_one():
    msg = rejected({"model": "m-gone"}, models=(entry("m-gone", availability=Availability.UNAVAILABLE), entry("m-1")))
    assert "no longer available" in msg and "Available: m-1" in msg


def test_unknown_model_blocks_approval():
    assert "not in this connection's catalog" in rejected({"model": "nope"})


def test_effort_is_rejected_for_a_provider_that_cannot_take_one_even_if_the_model_lists_it():
    assert "cannot set an effort per task" in rejected({"model": "m-1", "effort": "high"})
    assert "cannot set an effort per task" in rejected({"model": "m-2", "effort": "high"})


def test_unverified_manual_model_blocked_in_automatic_but_allowed_in_manual_mode():
    models = (manual_entry("owner-model", efforts=("low",)),)
    assert "unverified" in rejected({"model": "owner-model"}, mode=Mode.AUTOMATIC, models=models)
    approved, *_ = check({"model": "owner-model"}, mode=Mode.MANUAL, models=models)
    assert approved[0].values["model"] == "owner-model"


def test_policy_violation_in_any_layer_blocks_the_plan_and_names_the_layer():
    env, codex, _ = world()
    env["policy"] = OwnerPolicy(allowed_models=frozenset({"m-2"}), allowed_repositories=frozenset({REPO}))
    task = TaskRequest("t1", REPO, PROJECT, None, {"model": "m-1"})
    with pytest.raises(PlanRejected, match="set by task"):
        validate_plan([task], mode=Mode.MANUAL, base_layers={"session": {"connection_id": codex.id}}, **env)


def test_override_to_a_repository_outside_policy_is_rejected():
    env, codex, _ = world()
    task = TaskRequest("t1", 999, PROJECT, None, {})
    with pytest.raises(PlanRejected, match="repository"):
        validate_plan([task], mode=Mode.MANUAL, base_layers={"session": {"connection_id": codex.id}}, **env)


def test_disabled_and_unknown_profiles_are_refused():
    disabled = AgentProfile(id="p1", name="Off", enabled=False)
    assert "disabled" in rejected({}, profile=disabled)
    env, codex, _ = world()
    with pytest.raises(PlanRejected, match="unknown agent profile"):
        validate_plan([TaskRequest("t1", REPO, PROJECT, "ghost", {})], mode=Mode.MANUAL,
                      base_layers={"session": {"connection_id": codex.id}}, **env)


def test_profile_approval_requirement_is_carried_and_never_below_policy():
    strict = AgentProfile(id="p1", name="Careful", approval="per_task")
    approved, *_ = check({}, profile=strict)
    assert approved[0].approval is Approval.PER_TASK
    plain = AgentProfile(id="p2", name="Plain", approval="per_plan")
    assert check({}, profile=plain)[0][0].approval is Approval.PER_PLAN


def test_manager_only_and_unauthenticated_connections_cannot_run_workers():
    env, codex, _ = world()
    for change in (dict(role=Role.MANAGER), dict(auth_status=AuthStatus.EXPIRED)):
        env["connections"] = {codex.id: dataclasses.replace(codex, **change)}
        with pytest.raises(PlanRejected):
            validate_plan([TaskRequest("t1", REPO, PROJECT)], mode=Mode.MANUAL,
                          base_layers={"session": {"connection_id": codex.id}}, **env)


def test_no_connection_selected_is_an_error_not_a_default():
    env, *_ = world()
    with pytest.raises(PlanRejected, match="no connection selected"):
        validate_plan([TaskRequest("t1", REPO, PROJECT)], mode=Mode.MANUAL, base_layers={}, **env)


def test_provider_must_match_the_connection():
    assert "does not match the connection" in rejected({"provider": "claude_trigger"})


def conv(**changes):
    base = dict(id="conv-1", provider="codex_cloud", connection_id=None, project_id=PROJECT,
                external_ref="0198c1d2-3e4f-7a5b-8c6d-9e0f1a2b3c4d", origin="imported", state=State.ACTIVE)
    base.update(changes)
    return Conversation(**base)


def check_conv(conversation, overrides=None, **base):
    env, codex, _ = world(conversations=[dataclasses.replace(conversation, connection_id=base.pop("conn_id", None) or "x")])
    env["conversations"] = {"conv-1": dataclasses.replace(conversation, connection_id=codex.id)} \
        if conversation.connection_id is None else env["conversations"]
    layers = {"session": {"connection_id": codex.id, "conversation_id": "conv-1"}}
    task = TaskRequest("t1", REPO, PROJECT, None, overrides or {})
    return validate_plan([task], mode=Mode.EXISTING, base_layers=layers, **env)


def test_continuing_a_conversation_is_provider_resume_and_inherits_default_model():
    approved = check_conv(conv(), base={})
    assert approved[0].continuation == "provider_resume"


def test_continuing_cannot_change_model_on_codex_cloud_and_says_so():
    with pytest.raises(PlanRejected, match="cannot change model when continuing"):
        check_conv(conv(), {"model": "m-1"})


def test_account_and_project_default_models_are_dropped_not_applied_when_continuing():
    env, codex, _ = world()
    env["conversations"] = {"conv-1": dataclasses.replace(conv(), connection_id=codex.id)}
    layers = {"account": {"model": "m-2"}, "session": {"connection_id": codex.id, "conversation_id": "conv-1"}}
    approved = validate_plan([TaskRequest("t1", REPO, PROJECT)], mode=Mode.EXISTING, base_layers=layers, **env)
    assert "model" not in approved[0].values and "model is inherited from the conversation" in approved[0].notes


@pytest.mark.parametrize("changes,text", [
    ({"project_id": "proj-b"}, "different project"), ({"state": State.ARCHIVED}, "archived"),
    ({"state": State.EXPIRED}, "expired"), ({"state": State.INACCESSIBLE}, "inaccessible"),
    ({"project_id": None}, "Bind this conversation"), ({"external_ref": None}, "No provider reference"),
])
def test_conversation_selection_guards_apply_inside_plan_validation(changes, text):
    with pytest.raises(PlanRejected, match=text):
        check_conv(conv(**changes))


def test_conversation_of_another_provider_cannot_be_selected_on_this_connection():
    env, codex, claude = world()
    env["conversations"] = {"conv-1": conv(provider="claude_followup", connection_id=claude.id)}
    layers = {"session": {"connection_id": codex.id, "conversation_id": "conv-1"}}
    with pytest.raises(PlanRejected, match="different connection"):
        validate_plan([TaskRequest("t1", REPO, PROJECT)], mode=Mode.EXISTING, base_layers=layers, **env)


def test_claude_trigger_models_and_efforts_come_only_from_owner_declared_slots():
    env, codex, claude = world()
    layers = {"session": {"connection_id": claude.id, "environment_id": "slot-fast"}}
    ok = validate_plan([TaskRequest("t1", REPO, PROJECT)], mode=Mode.MANUAL, base_layers=layers, **env)
    assert any("owner-declared" in n for n in ok[0].notes)
    for overrides, text in (({"model": "claude-model-y"}, "cannot be changed per task"),
                            ({"effort": "max"}, "cannot be changed per task"), ({"environment_id": "slot-nope"}, "executor slots")):
        with pytest.raises(PlanRejected, match=text):
            validate_plan([TaskRequest("t1", REPO, PROJECT, None, overrides)], mode=Mode.MANUAL, base_layers=layers, **env)
    matching = validate_plan([TaskRequest("t1", REPO, PROJECT, None, {"model": "claude-model-x", "effort": "low"})],
                             mode=Mode.MANUAL, base_layers=layers, **env)
    assert matching[0].values["model"] == "claude-model-x"


def test_claude_trigger_cannot_continue_a_conversation():
    env, codex, claude = world()
    env["conversations"] = {"conv-1": conv(provider="claude_trigger", connection_id=claude.id,
                                           external_ref="session_01HJKLMNOPQRSTUVWXYZ")}
    layers = {"session": {"connection_id": claude.id, "conversation_id": "conv-1", "environment_id": "slot-fast"}}
    with pytest.raises(PlanRejected, match="cannot continue this conversation"):
        validate_plan([TaskRequest("t1", REPO, PROJECT)], mode=Mode.EXISTING, base_layers=layers, **env)


def test_every_problem_in_every_task_is_reported_together():
    env, codex, _ = world()
    tasks = [TaskRequest("a", REPO, PROJECT, None, {"model": "nope"}), TaskRequest("b", REPO, PROJECT, None, {}),
             TaskRequest("c", 999, PROJECT, None, {})]
    with pytest.raises(PlanRejected) as caught:
        validate_plan(tasks, mode=Mode.MANUAL, base_layers={"session": {"connection_id": codex.id}}, **env)
    assert set(caught.value.errors) == {"a", "c"}


def test_plan_digest_changes_with_any_override_so_approval_must_be_repeated():
    env, codex, _ = world()
    base = {"session": {"connection_id": codex.id}}

    def digest(overrides):
        return plan_digest(validate_plan([TaskRequest("t1", REPO, PROJECT, None, overrides)], mode=Mode.MANUAL,
                                         base_layers=base, **env))

    assert digest({"model": "m-1"}) == digest({"model": "m-1"}) != digest({"model": "m-2"})
