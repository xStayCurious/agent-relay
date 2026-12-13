"""Export the capability matrix for clients (the Kotlin prototype reads the same data)."""

import json
from pathlib import Path

from .capabilities import PROVIDERS


def capability_export():
    return {
        kind: {"display_name": d.display_name, "relay_login_required": d.relay_login_required,
               "policy_disabled": d.policy_disabled, "gates": list(d.gates),
               "cells": {cap.value: {"support": cell.support.value, "note": cell.note}
                         for cap, cell in sorted(d.cells.items(), key=lambda item: item[0].value)}}
        for kind, d in sorted(PROVIDERS.items())
    }


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[2] / "fixtures" / "capabilities.json"
    target.write_text(json.dumps(capability_export(), indent=1, sort_keys=True) + "\n")
