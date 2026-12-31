"""Entry-point discovery for pluggable domain validator packs (Apache-2.0 core hook).

External packages (such as `agent-register-enterprise`)
register domain validator packs under the Python entry-point group
`agent_register.validators` without coupling the core package to vertical packs.
"""

from __future__ import annotations

import sys
from importlib import metadata
from typing import Dict

from agent_register.validators.base import BaseValidator

VALIDATOR_ENTRY_POINT_GROUP = "agent_register.validators"


def _iter_validator_entry_points() -> Dict[str, metadata.EntryPoint]:
    if sys.version_info >= (3, 10):
        selected = metadata.entry_points(group=VALIDATOR_ENTRY_POINT_GROUP)
    else:  # pragma: no cover - Python 3.9 dict-style entry_points compatibility
        selected = metadata.entry_points().get(VALIDATOR_ENTRY_POINT_GROUP, ())
    return {ep.name: ep for ep in selected}


def discover_validator_packs() -> Dict[str, str]:
    """Return mapping of installed validator pack names to their import paths."""
    return {name: ep.value for name, ep in _iter_validator_entry_points().items()}


def load_validator_pack(name: str) -> BaseValidator:
    """Instantiate an installed pluggable domain validator pack by entry-point name."""
    packs = _iter_validator_entry_points()
    if name not in packs:
        available = ", ".join(sorted(packs)) or "none"
        raise LookupError(
            f"Validator pack '{name}' is not installed (available: {available}). "
            "Install `agent-register-enterprise` or register a custom entry point "
            f"under '{VALIDATOR_ENTRY_POINT_GROUP}'."
        )
    factory = packs[name].load()
    validator = factory()
    if not isinstance(validator, BaseValidator):
        raise TypeError(
            f"Entry point '{name}' did not return a BaseValidator instance (got {type(validator)!r})."
        )
    return validator
