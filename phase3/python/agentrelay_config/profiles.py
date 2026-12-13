"""Reusable agent profiles. Owner-editable templates, never tied to a project or an account."""

import re
import uuid
from dataclasses import dataclass, field, replace

from .config import AUTO, PERMISSIONS, Approval, ConfigError
from .text import clean_text

CONVERSATION_POLICIES = ("new", "continue_existing", "ask")


class ProfileError(ConfigError):
    pass


@dataclass(frozen=True)
class Fallback:
    provider: str
    model: str
    effort: str | None = None
    needs_confirmation: bool = True


@dataclass(frozen=True)
class AgentProfile:
    id: str
    name: str
    description: str = ""
    enabled: bool = True
    provider: str = AUTO
    model: str = AUTO
    effort: str | None = None
    role: str = "worker"
    instructions: str = ""
    environment: str | None = None
    conversation_policy: str = "new"
    repository_scope: tuple = ()  # numeric repository IDs. Empty: inherit the project's.
    permissions: str = "propose_changes"
    approval: str = "per_plan"
    max_concurrency: int = 1
    timeout_seconds: int = 1800
    fallbacks: tuple = ()
    review_required: bool = True
    testing_required: bool = True

    def __post_init__(self):
        if not (1 <= len(clean_text(self.name, 200)) <= 80) or clean_text(self.name, 200) != self.name:
            raise ProfileError("Name must be 1 to 80 plain characters")
        if len(self.description) > 400 or len(self.instructions) > 8000:
            raise ProfileError("Description or instructions too long")
        if self.permissions not in PERMISSIONS:
            raise ProfileError("Unknown permission set")
        if self.approval.upper() not in Approval.__members__ or self.approval == "none":
            raise ProfileError("Approval must be per_plan or per_task")
        if self.conversation_policy not in CONVERSATION_POLICIES:
            raise ProfileError("Unknown conversation policy")
        if not 1 <= self.max_concurrency <= 16 or not 30 <= self.timeout_seconds <= 86400:
            raise ProfileError("Concurrency 1..16 and timeout 30..86400 seconds")
        if not all(isinstance(r, int) and not isinstance(r, bool) and r > 0 for r in self.repository_scope):
            raise ProfileError("Repository scope must hold numeric repository IDs")
        if len(self.fallbacks) > 5 or not all(isinstance(f, Fallback) and f.model != AUTO for f in self.fallbacks):
            raise ProfileError("Fallbacks must be explicit models, at most five")
        if self.role not in {"manager", "worker", "reviewer"}:
            raise ProfileError("Unknown role")


class ProfileStore:
    """In-memory stand-in for the relay table. Same rules as the relay must apply."""

    def __init__(self):
        self._profiles = {}

    def _unique(self, name, ignore=None):
        if any(p.name.casefold() == name.casefold() for p in self._profiles.values() if p.id != ignore):
            raise ProfileError("A profile with this name already exists")

    def create(self, **fields):
        profile = AgentProfile(id=str(uuid.uuid4()), **fields)
        self._unique(profile.name)
        self._profiles[profile.id] = profile
        return profile

    def edit(self, profile_id, **changes):
        old = self.get(profile_id)
        new = replace(old, **changes)
        self._unique(new.name, ignore=old.id)
        self._profiles[old.id] = new
        return new

    def duplicate(self, profile_id, name):
        return self.create(**self._copy_fields(profile_id, name))

    def _copy_fields(self, profile_id, name):
        fields = dict(self.get(profile_id).__dict__)
        fields.pop("id")
        fields["name"] = name
        return fields

    def set_enabled(self, profile_id, enabled):
        return self.edit(profile_id, enabled=enabled)

    def delete(self, profile_id):
        self.get(profile_id)
        del self._profiles[profile_id]

    def get(self, profile_id):
        try:
            return self._profiles[profile_id]
        except KeyError:
            raise ProfileError("Unknown profile") from None

    def list(self, *, enabled_only=False):
        return [p for p in self._profiles.values() if p.enabled or not enabled_only]


def example_profiles():
    """Ordinary starting points. Provider and model stay automatic, so no model name is baked in."""
    return [
        dict(name="Lead engineer", role="worker", instructions="Own the design and the integration of a change.",
             permissions="write_branch", approval="per_plan"),
        dict(name="Creative developer", role="worker", instructions="Explore unconventional approaches and prototype them.",
             permissions="propose_changes", approval="per_plan"),
        dict(name="Independent security reviewer", role="reviewer", instructions="Review for vulnerabilities. Never edit.",
             permissions="read_only", approval="per_task", conversation_policy="new"),
        dict(name="Architecture specialist", role="reviewer", instructions="Assess structure, boundaries and risk.",
             permissions="read_only", approval="per_plan"),
        dict(name="Project manager", role="manager", instructions="Plan, split and sequence work. Do not write code.",
             permissions="read_only", approval="per_plan"),
        dict(name="Quick bug fixer", role="worker", instructions="Make the smallest correct fix and test it.",
             permissions="propose_changes", approval="per_task", timeout_seconds=900),
    ]
