from dataclasses import replace

import pytest

from dispatch_contract import (
    DispatchSpec, ExternalRef, Reconciliation, ReconciliationStatus,
    spec_digest, spec_document, specification_path, validate_spec,
)

TASK = "11111111-1111-4111-8111-111111111111"
ATTEMPT = "22222222-2222-4222-8222-222222222222"
VECTOR = DispatchSpec(TASK, ATTEMPT, "example/demo", 12, "main", "a" * 40,
                      "claude/agentrelay-result", "b" * 40, "", "Café\nBuild",
                      ("src/file.py",), (), ("Tests pass",), ("Run pytest",), "claude")
GOLDEN = (
    b'{"acceptance_criteria":["Tests pass"],"agent":"claude","allowed_paths":["src/file.py"],'
    b'"base_branch":"main","base_sha":"' + b"a" * 40 + b'","dependencies":[],'
    b'"project":"example/demo","prompt":"Caf\\u00e9\\nBuild","repository_id":12,'
    b'"result_branch":"claude/agentrelay-result","schema":"agentrelay.task-spec/1",'
    b'"task_id":"' + TASK.encode() + b'","testing":["Run pytest"]}'
)


def test_shared_spec_vector():
    assert spec_document(VECTOR) == GOLDEN
    digest = spec_digest(VECTOR)
    assert digest == "30ca7f3ea61e1f013fdc28d147c549b40a9fcbea7e17e9682b2c042bb4850505"
    spec = replace(VECTOR, spec_digest=digest)
    validate_spec(spec, published=True)
    assert specification_path(spec) == f"specs/{TASK}/{digest}.json"
    assert spec_document(replace(spec, attempt_id=TASK, spec_sha=None)) == GOLDEN


@pytest.mark.parametrize("changes", [
    {"repository_id": 13}, {"base_sha": "c" * 40}, {"allowed_paths": ("other.py",)},
    {"prompt": "Different work"}, {"dependencies": (ATTEMPT,)},
    {"acceptance_criteria": ("Different outcome",)}, {"testing": ("Another test",)},
    {"base_branch": "develop"}, {"result_branch": "claude/other"}, {"agent": "codex"},
])
def test_approved_fields_are_bound(changes):
    with pytest.raises(ValueError):
        validate_spec(replace(VECTOR, spec_digest=spec_digest(VECTOR), **changes), published=True)


def test_reconciliation_cannot_smuggle_a_reference_into_absence():
    with pytest.raises(ValueError):
        Reconciliation(ReconciliationStatus.NOT_OBSERVED, ExternalRef("github_dispatch_pr", "12:5"))
    with pytest.raises(ValueError):
        Reconciliation(ReconciliationStatus.FOUND, ExternalRef("github_dispatch_pr", "some URL"))


@pytest.mark.parametrize("char", ["\x00", "\r", "\x1f", "\x7f", "\x85", "\u061c", "\u202e",
                                  "\u2067", "\ufeff", "\ud800"])
@pytest.mark.parametrize("field", ["prompt", "acceptance_criteria", "testing"])
def test_unsafe_approved_text_fails_even_with_matching_digest(char, field):
    value = f"Before{char}after"
    altered = replace(VECTOR, **{field: value if field == "prompt" else (value,)})
    with pytest.raises(ValueError):
        validate_spec(replace(altered, spec_digest=spec_digest(altered)), published=True)


def test_approved_text_preserves_tabs_newlines_and_international_text():
    spec = replace(VECTOR, prompt="سلام\n\tCafé", testing=("Line one\nLine two",))
    validate_spec(replace(spec, spec_digest=spec_digest(spec)), published=True)
