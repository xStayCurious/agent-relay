import pytest

from agentrelay_config.catalog import (Availability, CatalogError, EffortUnsupported, ModelCatalog, ModelUnavailable,
                                       ModelUnknown, Source, manual_entry)
from agentrelay_config.config import (AUTO, Approval, Confirmation, ConfigError, OwnerPolicy, PolicyViolation, compare,
                                      enforce, required_approval, resolve)
from tests.helpers import catalog_from_fixture, entry, fixture


@pytest.mark.parametrize("case", fixture("efforts.json")["cases"], ids=lambda c: f"{c['model']}/{c['effort']}/{c['outcome']}")
def test_model_and_effort_validation_vectors(case):
    catalog = catalog_from_fixture()
    errors = {"unknown_model": ModelUnknown, "unavailable": ModelUnavailable, "effort_unsupported": EffortUnsupported}
    if case["outcome"] == "ok":
        resolved, effort = catalog.resolve(case["model"], case["effort"], allow_unverified=case["allow_unverified"])
        assert effort == case["effective"] and resolved.id == case["model"]
    else:
        with pytest.raises(errors[case["outcome"]]):
            catalog.resolve(case["model"], case["effort"], allow_unverified=case["allow_unverified"])


def test_unavailable_model_is_never_substituted_but_alternatives_are_offered():
    catalog = catalog_from_fixture()
    with pytest.raises(ModelUnavailable) as caught:
        catalog.resolve("model-gone", "low")
    assert set(caught.value.alternatives) == {"model-wide", "model-narrow", "model-noeffort"}
    assert "model-gone" not in caught.value.alternatives  # offered to the owner, never applied


def test_unsupported_effort_is_rejected_not_downgraded():
    with pytest.raises(EffortUnsupported, match="supported: low, high"):
        catalog_from_fixture().resolve("model-narrow", "medium")


def test_discovery_flags_missing_models_unavailable_and_keeps_manual_entries():
    catalog = ModelCatalog([entry("old-a"), entry("old-b"), manual_entry("owner-model", efforts=("low",))])
    merged = catalog.merge_discovery([entry("old-a"), entry("new-c")], seen_at=99.0)
    assert merged.get("old-b").availability is Availability.UNAVAILABLE      # kept, flagged, not deleted
    assert merged.get("old-a").availability is Availability.AVAILABLE and merged.get("old-a").seen_at == 99.0
    assert merged.get("new-c").source is Source.DISCOVERED
    manual = merged.get("owner-model")
    assert manual.source is Source.MANUAL and manual.availability is Availability.UNVERIFIED
    with pytest.raises(ModelUnavailable):
        merged.resolve("old-b")


def test_manual_models_are_labeled_and_start_unverified():
    entry_ = manual_entry("custom-id")
    assert entry_.source is Source.MANUAL and entry_.availability is Availability.UNVERIFIED
    with pytest.raises(ModelUnavailable):
        ModelCatalog([entry_]).resolve("custom-id")


@pytest.mark.parametrize("bad", ["", "has space", "a" * 200, "-leading", "semi;colon", "new\nline"])
def test_model_identifiers_are_validated(bad):
    with pytest.raises(CatalogError):
        manual_entry(bad)


def test_display_text_from_a_provider_is_sanitised():
    spoofed = entry("safe-id")
    object.__setattr__(spoofed, "display_name", spoofed.display_name)
    from agentrelay_config.catalog import ModelEntry
    hostile = ModelEntry("safe-id", "Fast‮ gnirts​\x00name\n", Source.DISCOVERED)
    assert hostile.display_name == "Fast gnirts name"


def test_duplicate_models_and_bad_defaults_are_rejected():
    with pytest.raises(CatalogError):
        ModelCatalog([entry("a"), entry("a")])
    with pytest.raises(CatalogError):
        entry("a", efforts=("low",), default="high")


@pytest.mark.parametrize("case", fixture("precedence.json")["cases"], ids=lambda c: c["name"])
def test_configuration_precedence_vectors(case):
    resolved = resolve(case["layers"])
    assert resolved.values == case["values"] and resolved.provenance == case["provenance"]


@pytest.mark.parametrize("case", fixture("precedence.json")["errors"], ids=lambda c: c["name"])
def test_unknown_layers_and_fields_are_errors(case):
    with pytest.raises(ConfigError):
        resolve(case["layers"])


def test_layer_order_matches_the_shared_fixture():
    from agentrelay_config.config import LAYERS
    assert list(LAYERS) == fixture("precedence.json")["layers_low_to_high"]


POLICY = OwnerPolicy(allowed_providers=frozenset({"codex_cloud"}), allowed_models=frozenset({"m-ok"}),
                     allowed_efforts=frozenset({"low"}), allowed_repositories=frozenset({7}),
                     permission_ceiling="propose_changes")


def test_policy_filters_the_resolved_result_and_names_the_layer():
    with pytest.raises(PolicyViolation) as caught:
        enforce(resolve({"account": {"model": "m-ok"}, "task": {"model": "m-evil"}}), POLICY, repository_id=7)
    assert caught.value.layer == "task" and caught.value.field == "model"
    for layers in ({"profile": {"provider": "claude_trigger"}}, {"session": {"effort": "max"}},
                   {"profile": {"permissions": "write_branch"}}):
        with pytest.raises(PolicyViolation):
            enforce(resolve(layers), POLICY, repository_id=7)
    with pytest.raises(PolicyViolation):
        enforce(resolve({}), POLICY, repository_id=8)
    enforce(resolve({"task": {"model": "m-ok", "effort": "low", "permissions": "read_only"}}), POLICY, repository_id=7)


def test_auto_cannot_smuggle_past_a_policy_that_restricts_the_field():
    enforce(resolve({"task": {"model": AUTO}}), POLICY, repository_id=7)  # auto defers to the router, which re-checks


def test_approval_is_the_stricter_of_policy_and_profile():
    assert required_approval(OwnerPolicy(approval_floor=Approval.PER_TASK), "per_plan") is Approval.PER_TASK
    assert required_approval(OwnerPolicy(approval_floor=Approval.PER_PLAN), "per_task") is Approval.PER_TASK
    assert required_approval(OwnerPolicy(approval_floor=Approval.PER_PLAN), "per_plan") is Approval.PER_PLAN


def test_requested_versus_effective_is_never_back_filled():
    requested = resolve({"task": {"model": "m-1", "effort": "high"}})
    none = compare(requested, None, "none")
    assert {k: v.status for k, v in none.fields.items()} == {"model": Confirmation.UNCONFIRMED,
                                                             "effort": Confirmation.UNCONFIRMED}
    assert all(v.effective is None for v in none.fields.values())
    partial = compare(requested, {"model": "m-1"})
    assert partial.fields["model"].status is Confirmation.CONFIRMED
    assert partial.fields["effort"].status is Confirmation.UNCONFIRMED
    downgraded = compare(requested, {"model": "m-1", "effort": "medium"})
    assert downgraded.fields["effort"].status is Confirmation.MISMATCH
    assert downgraded.fields["effort"].requested == "high" and downgraded.fields["effort"].effective == "medium"


def test_owner_declared_values_are_never_marked_confirmed():
    requested = resolve({"task": {"model": "m-1"}})
    declared = compare(requested, {"model": "m-1"}, "owner_declared")
    assert declared.fields["model"].status is Confirmation.UNCONFIRMED


def test_a_model_without_effort_support_says_so_instead_of_listing_levels():
    with pytest.raises(EffortUnsupported, match="does not expose reasoning effort"):
        catalog_from_fixture().resolve("model-noeffort", "low")
