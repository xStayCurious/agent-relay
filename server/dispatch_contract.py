"""Versioned specification and provider boundaries shared by the relay and adapters."""

import hashlib
import json
import re
from dataclasses import dataclass
from enum import Enum
from typing import Protocol
from unicodedata import category
from uuid import UUID

from projects import canonical_project

SPEC_VERSION = "agentrelay.task-spec/1"


@dataclass(frozen=True)
class DispatchSpec:
    task_id: str
    attempt_id: str
    project: str
    repository_id: int
    base_branch: str
    base_sha: str
    result_branch: str
    spec_sha: str | None
    spec_digest: str
    prompt: str
    allowed_paths: tuple[str, ...]
    dependencies: tuple[str, ...] = ()
    acceptance_criteria: tuple[str, ...] = ()
    testing: tuple[str, ...] = ()
    agent: str = ""


@dataclass(frozen=True)
class ExternalRef:
    kind: str
    identifier: str


class NotSubmitted(Exception):
    """The provider did not receive or definitively rejected the triggering call."""


class SubmissionUncertain(Exception):
    """The triggering call may have taken effect. Never replay it."""


class ReconciliationStatus(str, Enum):
    FOUND = "found"
    NOT_OBSERVED = "not_observed"
    INDETERMINATE = "indeterminate"
    CONFLICT = "conflict"


@dataclass(frozen=True)
class Reconciliation:
    status: ReconciliationStatus
    reference: ExternalRef | None = None

    def __post_init__(self):
        if not isinstance(self.status, ReconciliationStatus):
            raise ValueError("Invalid reconciliation status")
        if (self.status is ReconciliationStatus.FOUND) != (self.reference is not None):
            raise ValueError("Only uniquely found work can carry a reference")
        if self.reference is not None:
            validate_reference(self.reference)


class DispatchAdapter(Protocol):
    async def submit(self, spec: DispatchSpec) -> ExternalRef:
        """Make at most one triggering call and acknowledge only a stable reference."""
        ...

    async def reconcile(self, spec: DispatchSpec, reference: ExternalRef | None) -> Reconciliation:
        """Observe provider state without creating or modifying external work."""
        ...


def spec_document(spec: DispatchSpec) -> bytes:
    """Exact approved bytes. Only attempt and publication metadata are excluded."""
    fields = {
        name: getattr(spec, name) for name in (
            "task_id", "project", "repository_id", "base_branch", "base_sha",
            "result_branch", "prompt", "allowed_paths", "dependencies",
            "acceptance_criteria", "testing", "agent",
        )
    }
    fields["schema"] = SPEC_VERSION
    return json.dumps(fields, sort_keys=True, ensure_ascii=True, separators=(",", ":"),
                      allow_nan=False).encode("ascii")


def spec_digest(spec: DispatchSpec) -> str:
    return hashlib.sha256(spec_document(spec)).hexdigest()


def specification_path(spec: DispatchSpec) -> str:
    return f"specs/{spec.task_id}/{spec.spec_digest}.json"


def is_uuid(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


def is_sha(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{40}", value) is not None


def valid_branch(value):
    return (isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,199}", value)
            and ".." not in value and not value.endswith(".")
            and all(part and not part.startswith(".") and not part.endswith(".lock")
                    for part in value.split("/")))


def safe_path(value):
    return (
        isinstance(value, str)
        and re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", value) is not None
        and all(part not in {".", ".."} and not part.lower().startswith(".git")
                for part in value.split("/"))
    )


def valid_text_list(values, limit, predicate):
    return (isinstance(values, (list, tuple)) and len(values) <= limit
            and all(predicate(value) for value in values))


def safe_approved_text(value):
    return isinstance(value, str) and all(
        char in "\n\t" or category(char) not in {"Cc", "Cf", "Cs"}
        for char in value
    )


def nonblank(value):
    return safe_approved_text(value) and bool(value.strip()) and len(value) <= 2000


def validate_spec(spec: DispatchSpec, *, published=False, require_attempt=True):
    if (not is_uuid(spec.task_id) or (require_attempt and not is_uuid(spec.attempt_id))
            or type(spec.repository_id) is not int or spec.repository_id <= 0
            or not isinstance(spec.project, str) or canonical_project(spec.project) != spec.project
            or not valid_branch(spec.base_branch) or not valid_branch(spec.result_branch)
            or spec.base_branch == spec.result_branch or not is_sha(spec.base_sha)
            or ((published or spec.spec_sha is not None) and not is_sha(spec.spec_sha))
            or spec.agent not in {"codex", "claude"}
            or not safe_approved_text(spec.prompt) or not spec.prompt.strip()
            or len(spec.prompt.encode("utf-8")) > 64 * 1024
            or not spec.allowed_paths or not valid_text_list(spec.allowed_paths, 25, safe_path)
            or len(set(spec.allowed_paths)) != len(spec.allowed_paths)
            or not valid_text_list(spec.dependencies, 20, is_uuid)
            or spec.task_id in spec.dependencies or len(set(spec.dependencies)) != len(spec.dependencies)
            or not spec.acceptance_criteria or not valid_text_list(spec.acceptance_criteria, 12, nonblank)
            or not spec.testing or not valid_text_list(spec.testing, 12, nonblank)
            or spec.spec_digest != spec_digest(spec)):
        raise ValueError("Invalid or mismatched dispatch specification")


def validate_reference(reference: ExternalRef):
    identifier = reference.identifier
    if not isinstance(identifier, str) or len(identifier) > 128:
        raise ValueError("Invalid provider reference")
    if reference.kind == "codex_thread" and is_uuid(identifier):
        return
    if reference.kind == "github_dispatch_pr" and re.fullmatch(r"[1-9][0-9]{0,18}:[1-9][0-9]{0,18}", identifier):
        return
    raise ValueError("Unknown or malformed provider reference")
