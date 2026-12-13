import pytest

from agentrelay_config.capabilities import AVAILABLE, PROVIDERS, Cap, Support, control_state, descriptor
from agentrelay_config.connections import AuthStatus, Role, new_connection


def test_every_provider_describes_every_capability():
    for kind, provider in PROVIDERS.items():
        missing = [cap for cap in Cap if cap not in provider.cells]
        assert not missing, f"{kind} has no entry for {missing}"


def test_no_cell_claims_live_account_verification():
    """Nothing has been verified against a live account. This test must change with the first pilot."""
    assert not [(k, c) for k, p in PROVIDERS.items() for c, cell in p.cells.items()
                if cell.support is Support.LIVE_VERIFIED]


def test_documented_claims_that_shaped_the_design():
    codex, trigger, followup = descriptor("codex_cloud"), descriptor("claude_trigger"), descriptor("claude_followup")
    assert codex.cell(Cap.SET_EFFORT_ON_START).support is Support.UNSUPPORTED
    assert codex.cell(Cap.BRANCH).support is Support.UNSUPPORTED
    assert codex.cell(Cap.CHANGE_MODEL_ON_FOLLOW_UP).support is Support.UNSUPPORTED
    assert trigger.cell(Cap.FOLLOW_UP).support is Support.UNSUPPORTED
    assert trigger.cell(Cap.SET_MODEL_ON_START).support is Support.UNSUPPORTED
    assert trigger.cell(Cap.EXECUTOR_SLOTS).support is Support.DOCUMENTED
    assert followup.cell(Cap.BRANCH).support is Support.UNSUPPORTED
    assert followup.cell(Cap.DISCOVER_MODELS).support is Support.UNSUPPORTED  # needs an API key, out of scope
    assert followup.relay_login_required and "relay_host_claude_login_decision" in followup.gates


def test_unsupported_and_unknown_controls_are_disabled_with_a_reason():
    codex = descriptor("codex_cloud")
    effort = control_state(codex, Cap.SET_EFFORT_ON_START, gates_cleared=frozenset(codex.gates))
    assert not effort.enabled and effort.support is Support.UNSUPPORTED and effort.reason
    envs = control_state(codex, Cap.DISCOVER_ENVIRONMENTS, gates_cleared=frozenset(codex.gates))
    assert not envs.enabled and envs.support is Support.UNKNOWN


def test_available_capability_is_still_gated_until_gates_clear():
    followup = descriptor("claude_followup")
    assert not control_state(followup, Cap.FOLLOW_UP).enabled
    assert "relay_host_claude_login_decision" in control_state(followup, Cap.FOLLOW_UP).reason
    assert control_state(followup, Cap.FOLLOW_UP, gates_cleared=frozenset(followup.gates)).enabled


@pytest.mark.parametrize("kind", ["codex_local", "claude_local"])
def test_local_sessions_are_disabled_by_policy_even_if_documented(kind):
    d = descriptor(kind)
    state = control_state(d, Cap.FOLLOW_UP, gates_cleared=frozenset(d.gates))
    assert not state.enabled and "policy" in state.reason.lower()
    assert d.cell(Cap.FOLLOW_UP).support in AVAILABLE


def test_unknown_provider_is_rejected():
    with pytest.raises(ValueError):
        descriptor("made_up")
    with pytest.raises(ValueError):
        new_connection("made_up", "x")


def test_capability_fixture_matches_the_code():
    import json
    from tests.helpers import FIXTURES
    from agentrelay_config.export import capability_export
    assert json.loads((FIXTURES / "capabilities.json").read_text()) == capability_export()
