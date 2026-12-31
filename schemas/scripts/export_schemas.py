"""Export v1 JSON Schemas from Pydantic models and verify zero schema drift."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, Type

from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "packages" / "agent-register" / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from agent_register.core.models import (  # noqa: E402
    EpistemicAuditEvent,
    EpistemicOutput,
    RegisterPolicySet,
    ToolEvidence,
    UIAffordancePayload,
)

SCHEMA_DIR = ROOT / "schemas" / "v1"

SCHEMA_TARGETS: Dict[str, Type[BaseModel]] = {
    "tool_metadata.schema.json": ToolEvidence,
    "register_policy.schema.json": RegisterPolicySet,
    "epistemic_output.schema.json": EpistemicOutput,
    "ui_affordance.schema.json": UIAffordancePayload,
    "audit_event.schema.json": EpistemicAuditEvent,
}


def render_schema(model: Type[BaseModel], filename: str) -> str:
    schema = model.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = f"https://agent-register.dev/schemas/v1/{filename}"
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Export or check v1 epistemic JSON Schemas.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit non-zero if generated schemas differ from committed files.",
    )
    args = parser.parse_args()

    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    drifted = []

    for filename, model in SCHEMA_TARGETS.items():
        target = SCHEMA_DIR / filename
        expected = render_schema(model, filename)
        if args.check:
            if not target.exists() or target.read_text(encoding="utf-8") != expected:
                drifted.append(filename)
        else:
            target.write_text(expected, encoding="utf-8")
            print(f"Exported {target.relative_to(ROOT)}")

    if args.check:
        if drifted:
            print(f"Schema drift detected in: {', '.join(drifted)}", file=sys.stderr)
            return 1
        print("All v1 JSON Schemas match Pydantic models.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
