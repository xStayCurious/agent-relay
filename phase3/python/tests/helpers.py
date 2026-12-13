import json
from pathlib import Path

from agentrelay_config.capabilities import descriptor
from agentrelay_config.catalog import Availability, ModelCatalog, ModelEntry, Source
from agentrelay_config.config import Approval, OwnerPolicy
from agentrelay_config.connections import AuthStatus, Environment, Role, new_connection
from agentrelay_config.profiles import ProfileStore

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def fixture(name):
    return json.loads((FIXTURES / name).read_text())


def entry(model_id, efforts=("low", "high"), default="high", source=Source.DISCOVERED,
          availability=Availability.AVAILABLE):
    return ModelEntry(model_id, model_id, source, tuple(efforts), default, availability, 1.0)


def catalog_from_fixture():
    return ModelCatalog(ModelEntry(c["id"], c["id"], Source(c["source"]), tuple(c["efforts"]), c["default_effort"],
                                   Availability(c["availability"])) for c in fixture("efforts.json")["catalog"])


REPO = 4242
POLICY = OwnerPolicy(allowed_repositories=frozenset({REPO}), approval_floor=Approval.PER_PLAN)


def codex_connection(**changes):
    fields = dict(auth_status=AuthStatus.VERIFIED, repositories=(REPO,))
    fields.update(changes)
    return new_connection("codex_cloud", "Codex worker", Role.WORKER, **fields)


def claude_connection(**changes):
    fields = dict(auth_status=AuthStatus.VERIFIED, repositories=(REPO,), environments=(
        Environment("slot-fast", "Fast slot", "claude-model-x", "low"),
        Environment("slot-deep", "Deep slot", "claude-model-y", "max")))
    fields.update(changes)
    return new_connection("claude_trigger", "Claude executor", Role.WORKER, **fields)
