# Agent Register Licensing

This entire repository — including the epistemic governance protocol core, JSON Schemas, regulated domain validator packs, control-plane pipelines, React UI affordance components, and synthetic clinical reconciliation benchmark — is open-source software licensed under the **Apache License, Version 2.0** (see [`LICENSE`](LICENSE)).

## License Map by Directory

| Path / Package | License | Scope & Intended Use |
|---|---|---|
| `schemas/v1/` | **Apache-2.0** | Language-agnostic Draft 2020-12 JSON Schemas (`_epistemic` tool metadata, register policy, output contract, UI affordance contract, audit event). |
| `packages/agent-register/` (`agent-register`) | **Apache-2.0** | Protocol core: Pydantic v2 models, `ContextRouter`, generic validators (`StalenessValidator`, `CompletenessValidator`, `ProvenanceValidator`), plugin discovery registry, and thin runtime framework adapters (MCP, LangGraph, OpenTelemetry, OpenAI Agents, Google ADK, CrewAI, Temporal). |
| `packages/agent-register-enterprise/` (`agent-register-enterprise`) | **Apache-2.0** | Regulated domain validator packs (including `ClinicalMedicationConflictValidator` and extension hooks for finance, legal, insurance, and aviation packs), pre-inference deterministic epistemic pre-scan pipeline, and closed-loop dwell-time/rubber-stamp escalation control plane. |
| `packages/ui-react/` (`@agent-register/ui`) | **Apache-2.0** | Headless epistemic UI affordance renderer, interactive working-draft checkpoints, and client-side dwell-time/rubber-stamp telemetry hooks (`useReviewTelemetry`). |
| `benchmarks/clinical-reconciliation/` | **Apache-2.0** | 40 synthetic clinical medication-reconciliation vignettes (zero PHI), dataset datasheet, scoring rubrics, and evaluation harness. |
