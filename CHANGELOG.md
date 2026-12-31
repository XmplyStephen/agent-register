# Changelog

## v0.1.0 (2026-12-06)

Initial release of the `agent-register` open-source epistemic governance stack and synthetic clinical reconciliation benchmark.

### Added
- **Core Epistemic Protocol (`agent_register.core`)**: Pydantic v2 models (`ToolEvidence`, `SourceMetadata`, `EpistemicOutput`, `UIAffordancePayload`, `EpistemicAuditEvent`), canonical 4-register catalog, YAML-driven deterministic Context Router with clean fast-path routing, UI affordance compiler, and `EpistemicEnforcer`.
- **v1 JSON Schema Contracts (`schemas/v1/`)**: Draft 2020-12 JSON Schemas with automated CI drift detection.
- **Deterministic Validators (`agent_register.validators`)**: Generic staleness, completeness, and anti-spoofing provenance validators plus a pluggable clinical medication-conflict validator pack (`drug_classes.yaml` + `ClinicalMedicationConflictValidator`).
- **Runtime & Observability Adapters (`agent_register.adapters`)**: Thin adapters for MCP (`@epistemic_tool`, `EpistemicMCPClient`), LangGraph (`make_context_router_node`, `make_epistemic_validation_node`, `epistemic_routing_edge`), OpenTelemetry (`OpenTelemetryAuditExporter`, `OtelAuditLogger`), OpenAI Agents SDK, Google ADK, CrewAI, and Temporal durable HITL checkpoints.
- **40-Case Clinical Reconciliation Benchmark (`benchmarks/clinical-reconciliation/`)**: 30 synthetic planted-conflict/stale/degraded vignettes + 10 clean concordant negative controls, Gemini-first (`google-genai`) + offline mock ablation harness (`C0`–`C4b`), bootstrap 95% CIs, exact paired McNemar's tests, and publication table/SVG figure generator.
- **React Reference Viewer (`@agent-register/ui`)**: `WorkingDraftView`, `ConflictBanner`, `ProvenanceChip`, `SignOffCheckpoint`, `AuthoritativeCard`, `useReviewTelemetry`, and dual-condition vignette study demo.
- **Research & Reproducibility Kit (`research/`)**: `EXPERIMENTAL_PROTOCOL.md`, `CLINICIAN_STUDY_PROTOCOL.md`, and `ARTIFACT_CHECKLIST.md`.
