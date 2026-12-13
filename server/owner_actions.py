"""Audited mutations authorized by the separate owner capability."""
import json
import time
from dataclasses import asdict, replace

from dispatch import transition
from dispatch_contract import DispatchSpec, spec_digest, validate_spec
from manager import canonical


def record(db, operation, kind, subject, evidence):
    payload = canonical(evidence)
    existing = db.execute(
        "SELECT kind,subject,evidence FROM owner_actions WHERE operation_id=?", (operation,)
    ).fetchone()
    if existing:
        if existing != (kind, subject, payload):
            raise ValueError("Operation ID was used with different data")
        return False
    db.execute("INSERT INTO owner_actions VALUES (?,?,?,?,?,?)",
               (operation, kind, subject, "configured-owner", time.time(), payload))
    return True


def decode_spec(body, attempt=""):
    data = json.loads(body)
    for key in ("allowed_paths", "dependencies", "acceptance_criteria", "testing"):
        data[key] = tuple(data.get(key, ()))
    return replace(DispatchSpec(**data), attempt_id=attempt)


def update_template(db, spec, ordinal, *, base_sha=None, result_branch=None):
    spec = replace(spec, spec_sha=None, attempt_id="", base_sha=base_sha or spec.base_sha,
                   result_branch=result_branch or spec.result_branch)
    spec = replace(spec, spec_digest=spec_digest(spec))
    validate_spec(spec, require_attempt=False)
    db.execute("UPDATE planned_tasks SET spec=? WHERE task_id=?", (canonical(asdict(spec)), spec.task_id))
    transition(db, spec.task_id, ordinal, "queued")
