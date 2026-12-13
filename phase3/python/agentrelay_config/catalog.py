"""Model catalogs. Discovered where a provider supports it, labeled manual otherwise. Never substituted."""

import re
from dataclasses import dataclass, replace
from enum import Enum

from .text import clean_text

IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}")
EFFORT = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")


class Source(str, Enum):
    DISCOVERED = "discovered"
    MANUAL = "manual"


class Availability(str, Enum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    UNVERIFIED = "unverified"


class CatalogError(ValueError):
    pass


class ModelUnknown(CatalogError):
    pass


class ModelUnavailable(CatalogError):
    def __init__(self, message, alternatives=()):
        super().__init__(message)
        self.alternatives = tuple(alternatives)  # shown to the owner. Never applied automatically.


class EffortUnsupported(CatalogError):
    pass


@dataclass(frozen=True)
class ModelEntry:
    id: str
    display_name: str
    source: Source
    efforts: tuple = ()
    default_effort: str | None = None
    availability: Availability = Availability.UNVERIFIED
    seen_at: float | None = None

    def __post_init__(self):
        if not IDENT.fullmatch(self.id or ""):
            raise CatalogError("Invalid model identifier")
        if not all(EFFORT.fullmatch(level) for level in self.efforts) or len(set(self.efforts)) != len(self.efforts):
            raise CatalogError("Invalid effort levels")
        if self.default_effort is not None and self.default_effort not in self.efforts:
            raise CatalogError("Default effort must be one of the supported levels")
        object.__setattr__(self, "display_name", clean_text(self.display_name or self.id, 80))


def manual_entry(model_id, display_name=None, efforts=(), default_effort=None):
    """Owner-configured. Starts unverified and is always labeled manual."""
    return ModelEntry(model_id, display_name or model_id, Source.MANUAL, tuple(efforts), default_effort,
                      Availability.UNVERIFIED)


class ModelCatalog:
    def __init__(self, entries=()):
        self._entries = {}
        for entry in entries:
            if entry.id in self._entries:
                raise CatalogError("Duplicate model identifier")
            self._entries[entry.id] = entry

    def __iter__(self):
        return iter(self._entries.values())

    def get(self, model_id):
        return self._entries.get(model_id)

    def merge_discovery(self, discovered, seen_at):
        """Apply a provider discovery result. Never deletes a manual entry and never invents availability."""
        found = {entry.id: replace(entry, source=Source.DISCOVERED, availability=Availability.AVAILABLE,
                                   seen_at=seen_at) for entry in discovered}
        merged = dict(found)
        for old in self._entries.values():
            if old.id in found:
                continue
            if old.source is Source.DISCOVERED:
                merged[old.id] = replace(old, availability=Availability.UNAVAILABLE)  # kept, flagged
            else:
                merged[old.id] = old
        return ModelCatalog(merged.values())

    def alternatives(self, exclude=None):
        return tuple(entry.id for entry in self if entry.availability is Availability.AVAILABLE
                     and entry.id != exclude)

    def resolve(self, model_id, effort=None, *, allow_unverified=False):
        """Return (entry, effort). Raises instead of substituting or downgrading."""
        entry = self._entries.get(model_id)
        if entry is None:
            raise ModelUnknown(f"Model {model_id!r} is not in this connection's catalog")
        if entry.availability is Availability.UNAVAILABLE:
            raise ModelUnavailable(f"Model {entry.id!r} is no longer available on this connection",
                                   self.alternatives(entry.id))
        if entry.availability is Availability.UNVERIFIED and not allow_unverified:
            raise ModelUnavailable(f"Model {entry.id!r} is unverified; verify it or allow unverified models",
                                   self.alternatives(entry.id))
        return entry, validate_effort(entry, effort)


def validate_effort(entry, effort):
    """An unsupported effort is an error. The provider may silently downgrade, so we never ask it to."""
    if effort is None:
        return entry.default_effort
    if not EFFORT.fullmatch(effort or ""):
        raise EffortUnsupported("Invalid effort level")
    if not entry.efforts:
        raise EffortUnsupported(f"Model {entry.id!r} does not expose reasoning effort")
    if effort not in entry.efforts:
        raise EffortUnsupported(f"Effort {effort!r} is not supported by {entry.id!r}; supported: "
                                + ", ".join(entry.efforts))
    return effort
