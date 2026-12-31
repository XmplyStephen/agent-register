# Contributing to Agent Register

Thank you for your interest in contributing to `agent-register`.

## Design Principles
1. **Thin Core, Pluggable Adapters:** Keep `agent_register.core` free of orchestration-framework and domain-ontology lock-in. New frameworks belong in `adapters/`; domain conflict logic belongs in `validators/`.
2. **Deterministic First:** Prefer verifiable provenance links, freshness TTL checks, and schema enforcement over opaque LLM-as-a-judge rewrites.
3. **Zero Schema Drift:** Whenever you change a Pydantic model in `agent_register.core.models`, re-export JSON Schemas and regenerate TypeScript types via `make schemas`.
4. **Zero PHI:** Never commit real clinical, financial, or customer records. All benchmark scenarios must be synthetic and documented in `DATASHEET.md`.

## Development Workflow
```bash
make install-dev
make lint
make test
make schema-check
make eval-smoke
```

## Commit Style
We use [Conventional Commits](https://www.conventionalcommits.org/):
- `feat(core): ...`, `feat(mcp): ...`, `feat(evals): ...`, `feat(ui): ...`
- `fix(...): ...`, `docs(...): ...`, `test(...): ...`, `chore(...): ...`
