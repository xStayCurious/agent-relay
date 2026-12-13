"""Claude GitHub-trigger dispatch adapter (2A-04).

The adapter opens one pointer-only pull request per attempt in a private dispatch
repository. A natively configured Claude scheduled task, owned by the repository
owner's Claude account, reacts to ``pull_request.opened`` and runs in Anthropic's
cloud. This module never talks to Anthropic: it has no network code, reads no
environment variable and holds no credential. All GitHub access goes through the
injected :class:`DispatchGitHub` client, which the integrator supplies with a
GitHub App identity scoped to the dispatch (write) and target (read) repositories.

Dispatch is acknowledged by PR creation only. There is no session handle, status,
cancellation or follow-up. Completion is established elsewhere, from the pinned
result PR and CI evidence.
"""

import asyncio
import json
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Protocol

from dispatch_contract import (DispatchSpec, ExternalRef, NotSubmitted, Reconciliation, ReconciliationStatus,
                               SubmissionUncertain, is_sha, spec_document, specification_path,
                               validate_reference, validate_spec, valid_branch)

KIND = "github_dispatch_pr"
SCHEMA = "agentrelay.dispatch/1"
HEAD_NAMESPACE = "agentrelay"
CLAIM_NAMESPACE = "agentrelay-claims"
# HTTP statuses that prove GitHub refused to create the PR. Anything else, including
# a missing response, may mean the PR exists.
DEFINITE_REJECTIONS = frozenset({400, 401, 403, 404, 422, 429})


class GitHubRejected(Exception):
    """The client received an HTTP error response."""

    def __init__(self, status, *, already_exists=False):
        super().__init__(f"GitHub rejected the request ({status})")
        self.status = status
        self.already_exists = already_exists


class GitHubUnavailable(Exception):
    """Timeout, transport failure, server error or an unusable response."""


@dataclass(frozen=True)
class PullSnapshot:
    """One consistent view of a pull request taken at ``head_sha``. The client must
    compose ``files``, ``commits`` and ``pointer`` for that exact head."""

    number: int
    state: str
    draft: bool
    merged: bool
    author_id: int
    base_repo_id: int
    base_ref: str
    head_repo_id: int | None
    head_ref: str
    head_sha: str
    body: str
    files: tuple  # ((path, status), ...)
    commits: tuple  # ((sha, author_id, committer_id), ...)
    pointer: bytes | None
    created_at: float


class DispatchGitHub(Protocol):
    """Minimal GitHub surface. Reads are idempotent. Writes are used only by submit.

    Refs use the Git Database form ``heads/<branch>``. ``list_refs`` takes a ``heads/``
    prefix and returns full ``heads/...`` names, as GitHub's matching-refs endpoint does.
    """

    async def get_ref(self, repo_id: int, ref: str) -> str | None: ...
    async def list_refs(self, repo_id: int, prefix: str) -> tuple: ...
    async def is_ancestor(self, repo_id: int, ancestor: str, descendant: str) -> bool: ...
    async def get_file(self, repo_id: int, path: str, ref: str) -> bytes | None: ...
    async def list_pulls_by_head(self, repo_id: int, head_ref: str) -> tuple: ...
    async def get_pull(self, repo_id: int, number: int) -> PullSnapshot | None: ...
    async def create_ref(self, repo_id: int, ref: str, sha: str) -> None: ...
    async def put_file(self, repo_id: int, branch: str, path: str, content: bytes, message: str) -> str: ...
    async def create_pull(self, repo_id: int, *, title: str, body: str, head: str, base: str) -> int: ...


@dataclass(frozen=True)
class ClaudeTriggerConfig:
    dispatch_repository_id: int
    app_user_id: int
    target_repository_ids: frozenset
    dispatch_base_branch: str = "main"
    stall_after_seconds: int = 3600
    # Extra accepted committer user IDs. GitHub may report its own web-flow user for
    # API commits. Left empty, only the App itself is accepted (pilot item 13).
    extra_committer_ids: frozenset = field(default_factory=frozenset)

    def __post_init__(self):
        if (not _positive(self.dispatch_repository_id) or not _positive(self.app_user_id)
                or not self.target_repository_ids
                or not all(_positive(item) for item in self.target_repository_ids)
                or self.dispatch_repository_id in self.target_repository_ids
                or not valid_branch(self.dispatch_base_branch)
                or not all(_positive(item) for item in self.extra_committer_ids)
                or not _positive(self.stall_after_seconds)):
            raise ValueError("Invalid Claude trigger configuration")


@dataclass(frozen=True)
class Inspection:
    status: ReconciliationStatus
    reference: ExternalRef | None = None
    reason: str = ""
    snapshot: PullSnapshot | None = None


class Delivery(Enum):
    UNCONFIRMED = "unconfirmed"  # dispatch PR not positively identified
    PENDING = "pending"  # PR exists, inside the delivery window, nothing observed yet
    CLAIMED = "claimed"  # a claim ref exists. Hint only: a session likely started
    RESULT_PRESENT = "result_present"  # run result verification with the PR number
    STALLED = "stalled"  # window passed with no claim and no result: event likely dropped
    DUPLICATE_CLAIMS = "duplicate_claims"
    DUPLICATE_RESULTS = "duplicate_results"


@dataclass(frozen=True)
class Assessment:
    state: Delivery
    detail: str = ""


def _positive(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


# Deterministic attempt identity ---------------------------------------------------


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


def head_branch(spec):
    return f"{HEAD_NAMESPACE}/{spec.task_id}/{spec.attempt_id}"


def pointer_path(spec):
    return f"{HEAD_NAMESPACE}/dispatch/{spec.attempt_id}.json"


def claim_ref(spec):
    return f"{CLAIM_NAMESPACE}/{spec.attempt_id}"


def pointer_bytes(spec, config):
    """Identifiers and digests only. No instructions, prompt text or scope."""
    return canonical({
        "schema": SCHEMA, "task_id": spec.task_id, "attempt_id": spec.attempt_id,
        "spec_sha": spec.spec_sha, "spec_digest": spec.spec_digest,
        "spec_path": specification_path(spec), "claim_ref": claim_ref(spec),
        "dispatch_repository_id": config.dispatch_repository_id,
        "target_repository_id": spec.repository_id,
    }).encode()


def pr_title(spec):
    return f"AgentRelay dispatch {spec.attempt_id}"


def pr_body(spec):
    return "\n".join((f"Task: {spec.task_id}", f"Attempt: {spec.attempt_id}",
                      f"Spec: {spec.spec_digest}", f"Spec-SHA: {spec.spec_sha}",
                      f"Target-Repository-ID: {spec.repository_id}"))


class ClaudeTriggerAdapter:
    """Implements :class:`dispatch_contract.DispatchAdapter`."""

    def __init__(self, config: ClaudeTriggerConfig, github: DispatchGitHub):
        self.config = config
        self.github = github
        self._attempted = set()

    # Contract operations ------------------------------------------------------

    async def submit(self, spec: DispatchSpec) -> ExternalRef:
        self.validate(spec)
        config, gh = self.config, self.github
        repo, branch = config.dispatch_repository_id, head_branch(spec)
        if spec.attempt_id in self._attempted:
            raise SubmissionUncertain("This attempt already reached the submission boundary; reconcile")
        # Phase 1: read-only checks. A failure proves nothing was dispatched.
        try:
            await self._require_published_spec(spec)
            base_tip = await gh.get_ref(repo, f"heads/{config.dispatch_base_branch}")
            if base_tip is None:
                raise NotSubmitted("Dispatch base branch is missing")
            existing = await gh.list_pulls_by_head(repo, branch)
            branch_tip = await gh.get_ref(repo, f"heads/{branch}")
        except (GitHubRejected, GitHubUnavailable) as exc:
            raise NotSubmitted("Dispatch preconditions could not be read") from exc
        if existing or branch_tip is not None:
            # Another actor or an earlier process already used this identity.
            raise SubmissionUncertain("The attempt identity already exists in GitHub; reconcile")
        self._attempted.add(spec.attempt_id)
        # Phase 2: branch preparation. No PR exists, so no event can have fired.
        try:
            await gh.create_ref(repo, f"heads/{branch}", base_tip)
            await gh.put_file(repo, branch, pointer_path(spec), pointer_bytes(spec, config),
                              f"AgentRelay dispatch pointer {spec.attempt_id}")
        except (GitHubRejected, GitHubUnavailable) as exc:
            raise NotSubmitted("Dispatch branch could not be prepared") from exc
        # Phase 3: the only call that can start work. Made once, never repeated.
        try:
            number = await gh.create_pull(repo, title=pr_title(spec), body=pr_body(spec),
                                          head=branch, base=config.dispatch_base_branch)
        except GitHubRejected as exc:
            if exc.status in DEFINITE_REJECTIONS and not exc.already_exists:
                raise NotSubmitted(f"GitHub rejected PR creation ({exc.status})") from exc
            raise SubmissionUncertain(f"PR creation outcome unknown ({exc.status})") from exc
        except (GitHubUnavailable, asyncio.TimeoutError, OSError) as exc:
            raise SubmissionUncertain("PR creation response was not received") from exc
        if not _positive(number):
            raise SubmissionUncertain("GitHub returned an unusable PR number")
        try:
            snapshot = await gh.get_pull(repo, number)
        except (GitHubRejected, GitHubUnavailable, asyncio.TimeoutError, OSError) as exc:
            raise SubmissionUncertain("PR was created but could not be verified") from exc
        reason = self.mismatch(spec, snapshot, number)
        if reason:
            raise SubmissionUncertain(f"Created PR failed identity verification: {reason}")
        return self.reference(number)

    async def reconcile(self, spec: DispatchSpec, reference: ExternalRef | None) -> Reconciliation:
        inspection = await self.inspect(spec, reference)
        return Reconciliation(inspection.status, inspection.reference)

    # Read-only extensions -----------------------------------------------------

    async def inspect(self, spec: DispatchSpec, reference: ExternalRef | None) -> Inspection:
        """Read-only. Never creates, edits or closes anything."""
        self.validate(spec)
        config, gh = self.config, self.github
        repo, branch = config.dispatch_repository_id, head_branch(spec)
        numbers = tuple(await gh.list_pulls_by_head(repo, branch))
        if reference is not None:
            number = self.parse_reference(reference)
            if number is None:
                return Inspection(ReconciliationStatus.CONFLICT, reason="Recorded reference is not a dispatch PR of this repository")
            if set(numbers) - {number}:
                return Inspection(ReconciliationStatus.CONFLICT, reason="Another PR uses this attempt's head branch")
            numbers = (number,)
        if len(set(numbers)) > 1:
            return Inspection(ReconciliationStatus.CONFLICT, reason="Multiple PRs use this attempt's head branch")
        if not numbers:
            if reference is not None:
                return Inspection(ReconciliationStatus.CONFLICT, reason="Recorded PR is missing")
            tip = await gh.get_ref(repo, f"heads/{branch}")
            if tip:
                return Inspection(ReconciliationStatus.INDETERMINATE, reason="Branch exists without a PR")
            return Inspection(ReconciliationStatus.NOT_OBSERVED, reason="No dispatch evidence found")
        snapshot = await gh.get_pull(repo, numbers[0])
        reason = self.mismatch(spec, snapshot, numbers[0])
        if reason:
            return Inspection(ReconciliationStatus.CONFLICT, reason=reason, snapshot=snapshot)
        return Inspection(ReconciliationStatus.FOUND, self.reference(numbers[0]), snapshot=snapshot)

    async def assess_delivery(self, spec: DispatchSpec, reference: ExternalRef | None, *, now: float) -> Assessment:
        """Read-only view of what hosted execution left behind. Every state other than
        RESULT_PRESENT means: do not dispatch again."""
        inspection = await self.inspect(spec, reference)
        if inspection.status is not ReconciliationStatus.FOUND:
            return Assessment(Delivery.UNCONFIRMED, inspection.reason)
        gh = self.github
        claims = tuple(await gh.list_refs(self.config.dispatch_repository_id, f"heads/{claim_ref(spec)}"))
        if set(claims) - {f"heads/{claim_ref(spec)}"}:
            return Assessment(Delivery.DUPLICATE_CLAIMS, "More than one claim ref for this attempt")
        results = tuple(await gh.list_refs(spec.repository_id, f"heads/{spec.result_branch}"))
        if set(results) - {f"heads/{spec.result_branch}"}:
            return Assessment(Delivery.DUPLICATE_RESULTS, "Result branches beyond the approved branch exist")
        if results:
            return Assessment(Delivery.RESULT_PRESENT, "Verify the result PR against exact head and CI")
        if claims:
            return Assessment(Delivery.CLAIMED, "A claim exists. This is a hint, not evidence of progress")
        if now - inspection.snapshot.created_at > self.config.stall_after_seconds:
            return Assessment(Delivery.STALLED, "No claim or result inside the window. Owner decision required")
        return Assessment(Delivery.PENDING)

    # Identity checks ----------------------------------------------------------

    def reference(self, number):
        return ExternalRef(KIND, f"{self.config.dispatch_repository_id}:{number}")

    def parse_reference(self, reference):
        try:
            validate_reference(reference)
        except (ValueError, TypeError, AttributeError):
            return None
        match = re.fullmatch(r"([1-9][0-9]*):([1-9][0-9]*)", reference.identifier)
        if reference.kind != KIND or match is None or int(match[1]) != self.config.dispatch_repository_id:
            return None
        return int(match[2])

    def validate(self, spec):
        """Shared v1 validation plus this adapter's own limits. Runs before any call."""
        config = self.config
        try:
            if not isinstance(spec, DispatchSpec):
                raise ValueError("Not a DispatchSpec")
            validate_spec(spec, published=True)
        except Exception as exc:  # malformed input of any shape is a pre-dispatch rejection
            raise NotSubmitted("Invalid or unpublished approved specification") from exc
        if (spec.agent != "claude" or not spec.result_branch.startswith("claude/")
                or spec.repository_id not in config.target_repository_ids
                or spec.repository_id == config.dispatch_repository_id):
            raise NotSubmitted("Specification is not assigned to an approved Claude target")

    async def _require_published_spec(self, spec):
        config, gh = self.config, self.github
        content = await gh.get_file(config.dispatch_repository_id, specification_path(spec), spec.spec_sha)
        if content != spec_document(spec):
            raise NotSubmitted("Approved spec is not published at spec_sha with the expected content")
        tip = await gh.get_ref(config.dispatch_repository_id, f"heads/{config.dispatch_base_branch}")
        if tip is None or not await gh.is_ancestor(config.dispatch_repository_id, spec.spec_sha, tip):
            raise NotSubmitted("spec_sha is not on the protected dispatch base branch")

    def mismatch(self, spec, snapshot, number):
        """Return why a PR is not exactly this attempt's pointer PR, or None."""
        config = self.config
        if snapshot is None:
            return "PR not found"
        if snapshot.number != number:
            return "PR number mismatch"
        if snapshot.author_id != config.app_user_id:
            return "PR author is not the AgentRelay App"
        if snapshot.merged or snapshot.draft:
            return "PR is merged or draft"
        if snapshot.state not in {"open", "closed"}:
            return "Unknown PR state"
        if (snapshot.base_repo_id, snapshot.head_repo_id) != (config.dispatch_repository_id,) * 2:
            return "PR crosses repositories"
        if snapshot.base_ref != config.dispatch_base_branch or snapshot.head_ref != head_branch(spec):
            return "PR branches do not match the attempt identity"
        if snapshot.body != pr_body(spec):
            return "PR body is not exactly the pointer marker lines"
        if tuple(snapshot.files) != ((pointer_path(spec), "added"),):
            return "PR changes more than the pointer file"
        app = config.app_user_id
        if (not is_sha(snapshot.head_sha) or len(snapshot.commits) != 1
                or snapshot.commits[0][1] != app
                or snapshot.commits[0][2] not in ({app} | set(config.extra_committer_ids))):
            return "PR commits are not a single App-authored pointer commit"
        if snapshot.pointer != pointer_bytes(spec, config):
            return "Pointer content does not match the approved identifiers"
        return None
