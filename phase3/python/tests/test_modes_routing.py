import pytest

from agentrelay_config.catalog import Availability, ModelCatalog, Source, manual_entry
from agentrelay_config.config import AUTO, Approval, OwnerPolicy
from agentrelay_config.connections import AuthStatus, Role, new_connection
from agentrelay_config.modes import Chat, Mode, blocking_issues, switch_mode
from agentrelay_config.profiles import AgentProfile, Fallback
from agentrelay_config.routing import route
from tests.helpers import REPO, POLICY, entry


def _setup(models=(entry("m-1"), entry("m-2")), policy=POLICY, **conn):
    connection = new_connection("codex_cloud", "worker", Role.WORKER, auth_status=AuthStatus.VERIFIED,
                                repositories=(REPO,), **conn)
    return {connection.id: connection}, {connection.id: ModelCatalog(models)}, policy


def _profile(**changes):
    return AgentProfile(id="p", name="Auto", **changes)


def test_modes_switch_without_leaving_the_project_and_report_cleared_selections():
    chat = Chat("c", "proj-1", Mode.DIRECT, "prof", "conn", "m-1", "high", None)
    auto, notices = switch_mode(chat, Mode.AUTOMATIC)
    assert auto.project_id == "proj-1" and auto.profile_id == "prof" and auto.mode is Mode.AUTOMATIC
    assert auto.connection_id is None and auto.model is None and auto.effort is None
    assert {"connection", "model", "effort"} == {n.split(":")[0].replace("Cleared ", "") for n in notices}
    existing, _ = switch_mode(Chat("c", "proj-1", Mode.DIRECT, None, "conn", "m-1", "high", "conv"), "existing")
    assert existing.conversation_id == "conv" and existing.effort == "high" and existing.model is None
    for mode in Mode:
        assert switch_mode(chat, mode)[0].project_id == "proj-1"  # never a new project


def test_mode_readiness():
    assert blocking_issues(Chat("c", "p", Mode.AUTOMATIC)) == []
    assert blocking_issues(Chat("c", "p", Mode.DIRECT)) == ["Choose a connection", "Choose a model"]
    assert blocking_issues(Chat("c", "p", Mode.EXISTING)) == ["Choose a conversation"]
    assert blocking_issues(Chat("c", "p", Mode.DIRECT, connection_id="x", model="m")) == []


def test_router_picks_the_first_usable_candidate_deterministically():
    connections, catalogs, policy = _setup()
    decision = route(_profile(), policy, connections, catalogs, repository_id=REPO)
    assert decision.selected.model == "m-1" and not decision.fallback_used and decision.approval is Approval.PER_PLAN
    assert route(_profile(), policy, connections, catalogs, repository_id=REPO) == decision


def test_router_never_exceeds_policy_and_reports_every_reason():
    connections, catalogs, _ = _setup()
    strict = OwnerPolicy(allowed_models=frozenset({"other"}), allowed_repositories=frozenset({REPO}))
    decision = route(_profile(), strict, connections, catalogs, repository_id=REPO)
    assert decision.selected is None
    assert {r.reason for r in decision.refusals} == {"model outside the owner policy"}
    nobody = route(_profile(), POLICY, connections, catalogs, repository_id=999)
    assert nobody.selected is None and "repository outside the owner policy" in {r.reason for r in nobody.refusals}
    provider = OwnerPolicy(allowed_providers=frozenset({"claude_trigger"}), allowed_repositories=frozenset({REPO}))
    assert route(_profile(), provider, connections, catalogs, repository_id=REPO).selected is None


def test_router_never_picks_unavailable_or_unverified_or_wrong_role_or_unauthenticated():
    gone = entry("gone", availability=Availability.UNAVAILABLE)
    connections, catalogs, policy = _setup(models=(gone, manual_entry("manual", efforts=("low",))))
    decision = route(_profile(), policy, connections, catalogs, repository_id=REPO)
    assert decision.selected is None
    assert {"model unavailable", "model unverified"} <= {r.reason for r in decision.refusals}
    cid = next(iter(connections))
    for change, reason in ((dict(role=Role.MANAGER), "not a worker"), (dict(auth_status=AuthStatus.EXPIRED), "expired")):
        c2, k2, p2 = _setup()
        import dataclasses
        c2 = {k: dataclasses.replace(v, **change) for k, v in c2.items()}
        d = route(_profile(), p2, c2, k2, repository_id=REPO)
        assert d.selected is None and any(reason in r.reason for r in d.refusals)


def test_manual_models_are_excluded_from_automatic_mode_unless_the_owner_allows_it():
    manual = manual_entry("manual", efforts=("low",))
    connections, catalogs, policy = _setup(models=(manual,))
    assert route(_profile(), policy, connections, catalogs, repository_id=REPO).selected is None
    allowed = OwnerPolicy(allowed_repositories=frozenset({REPO}), allow_manual_models_in_auto=True)
    assert route(_profile(), allowed, connections, catalogs, repository_id=REPO).selected.model == "manual"
    # Manual and direct modes treat an unverified model as the owner's explicit choice.
    assert route(_profile(), policy, connections, catalogs, repository_id=REPO, mode="manual").selected.model == "manual"


def test_effort_the_provider_cannot_take_is_refused_not_dropped():
    connections, catalogs, policy = _setup()
    decision = route(_profile(effort="high"), policy, connections, catalogs, repository_id=REPO)
    assert decision.selected is None
    assert "provider cannot take an effort per task" in {r.reason for r in decision.refusals}


def test_concurrency_limit_is_enforced():
    connections, catalogs, policy = _setup()
    assert route(_profile(max_concurrency=2), policy, connections, catalogs, repository_id=REPO, running=1).selected
    blocked = route(_profile(max_concurrency=2), policy, connections, catalogs, repository_id=REPO, running=2)
    assert blocked.selected is None and "profile concurrency limit reached" in {r.reason for r in blocked.refusals}


def test_fallback_is_explicit_flagged_and_needs_confirmation():
    connections, catalogs, policy = _setup(models=(entry("backup"),))
    profile = _profile(model="primary-missing", fallbacks=(Fallback("codex_cloud", "backup"),))
    decision = route(profile, policy, connections, catalogs, repository_id=REPO)
    assert decision.selected.model == "backup" and decision.fallback_used and decision.needs_owner_confirmation
    assert any(r.candidate.endswith("primary-missing") for r in decision.refusals)  # the miss is recorded, not hidden
    silent = _profile(model="primary-missing")  # no declared fallback: the router refuses instead of improvising
    assert route(silent, policy, connections, catalogs, repository_id=REPO).selected is None


def test_fallback_still_obeys_policy():
    connections, catalogs, _ = _setup(models=(entry("backup"),))
    policy = OwnerPolicy(allowed_models=frozenset({"primary-missing"}), allowed_repositories=frozenset({REPO}))
    profile = _profile(model="primary-missing", fallbacks=(Fallback("codex_cloud", "backup", needs_confirmation=False),))
    assert route(profile, policy, connections, catalogs, repository_id=REPO).selected is None


def test_routing_never_lowers_the_approval_floor():
    connections, catalogs, _ = _setup()
    strict = OwnerPolicy(allowed_repositories=frozenset({REPO}), approval_floor=Approval.PER_TASK)
    assert route(_profile(approval="per_plan"), strict, connections, catalogs, repository_id=REPO).approval \
        is Approval.PER_TASK
    assert route(_profile(approval="per_task"), POLICY, connections, catalogs, repository_id=REPO).approval \
        is Approval.PER_TASK


def test_router_has_no_conversation_input_so_it_cannot_cross_projects():
    import inspect
    assert "conversation" not in " ".join(inspect.signature(route).parameters)


def test_a_verified_manual_model_is_still_excluded_from_automatic_mode_by_default():
    import dataclasses
    verified = dataclasses.replace(manual_entry("manual", efforts=("low",)), availability=Availability.AVAILABLE)
    connections, catalogs, policy = _setup(models=(verified,))
    decision = route(_profile(), policy, connections, catalogs, repository_id=REPO)
    assert decision.selected is None
    assert "manual models are not allowed in automatic mode" in {r.reason for r in decision.refusals}
    assert route(_profile(), policy, connections, catalogs, repository_id=REPO, mode="manual").selected.model == "manual"
