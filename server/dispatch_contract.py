"""Interfaces between the durable relay and external execution providers."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class DispatchSpec:
    task_id: str
    attempt_id: str
    project: str
    repository_id: int
    base_branch: str
    base_sha: str
    result_branch: str
    spec_sha: str
    spec_digest: str
    prompt: str
    allowed_paths: tuple[str, ...]


@dataclass(frozen=True)
class ExternalRef:
    kind: str
    identifier: str


class DispatchAdapter(Protocol):
    async def submit(self, spec: DispatchSpec) -> ExternalRef:
        """Make at most one submission call. Acknowledge only a stable reference."""
        ...

    async def reconcile(self, spec: DispatchSpec, reference: ExternalRef | None) -> ExternalRef | None:
        """Read external state. Return None when the attempt cannot be uniquely identified."""
        ...
