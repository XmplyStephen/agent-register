# Agent Register

**Epistemic Governance, Provenance Enforcement, and UI Affordance Middleware for Enterprise AI Agents**

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

Enterprise AI agents rarely fail only because of security leaks or obvious hallucinations. A quieter failure mode occurs when multi-agent orchestration pipelines silently resolve conflicting or stale tool data into smooth, authoritative prose—triggering automation bias even among domain experts.

`agent-register` provides the missing **epistemic plumbing layer** between tool outputs, agent synthesis, and human operator interfaces:

1. **Epistemic Tool Metadata Envelope (`_epistemic`)** — Propagates source freshness (`synced_at`, `ttl_seconds`), authority tier (`system_of_record` vs. `derived_note`), and coverage (`complete` / `partial` / `degraded`) across MCP and enterprise APIs.
2. **Deterministic Context Router & Schema Enforcement** — Maps `stakes × evidence_ambiguity × staleness × audience` to one of four canonical registers (`sparring_partner`, `careful_synthesizer`, `crisp_operator`, `steady_concierge`) and enforces typed provenance links, data-gap disclosures, and pluggable domain conflict validators.
3. **Headless UI Affordance Contract (`@agent-register/ui`)** — Emits structured UI directives (`working_draft`, `conflict_banner`, `checkpoint_required`) and captures review dwell-time / rubber-stamping telemetry alongside OpenTelemetry audit events.
4. **40-Case Synthetic Clinical Reconciliation Benchmark** — An open-source planted-conflict & stale-feed evaluation harness (30 conflict/stale/degraded vignettes + 10 clean negative controls) for measuring **Silent Conflict Resolution Rate (SCRR)** and **False-Friction Rate (FFR)**.

> **Disclaimer:** Research and governance middleware only. Not a medical device (SaMD). All clinical vignettes are 100% synthetic with zero PHI. See [`DISCLAIMER_CLINICAL.md`](DISCLAIMER_CLINICAL.md).

## Quickstart

```bash
# Install core SDK + dev/eval dependencies
make install-dev

# Run unit, JSON Schema contract, and offline adapter integration tests
make test

# Run the 40-case clinical reconciliation benchmark (offline deterministic mock)
make eval-smoke

# Generate publication metrics tables & charts
make reproduce-paper
```

## Optional Runtime Extras

Install only the adapters your stack uses:

```bash
pip install "agent-register[mcp,langgraph,otel]"
pip install "agent-register[openai,adk,crewai,temporal]"
pip install "agent-register[evals]"
```

## Repository Layout & Licensing

The entire repository is open source under the **Apache License, Version 2.0** (see [`LICENSE`](LICENSE) and [`LICENSING.md`](LICENSING.md)):

- `schemas/v1/` — Language-agnostic JSON Schemas (Draft 2020-12) for tool metadata, policies, outputs, UI affordances, and audit events.
- `packages/agent-register/` — Protocol core: Pydantic v2 models, Context Router, generic deterministic validators (`C4a`), entry-point plugin loader, and thin runtime adapters (MCP, LangGraph, OpenTelemetry, OpenAI Agents, Google ADK, CrewAI, Temporal).
- `packages/agent-register-enterprise/` — Regulated domain validator packs (`C4b`, including clinical pharmacology conflict checks), pre-inference deterministic epistemic pre-scan pipeline, and closed-loop dwell-time/rubber-stamp escalation monitor.
- `packages/ui-react/` — TypeScript + React headless UI affordance renderer and dwell-time/rubber-stamp telemetry study harness.
- `benchmarks/clinical-reconciliation/` — 40 synthetic clinical vignettes (zero PHI), datasheet, multi-model ablation harness, and statistical reporting.
- `examples/` — Runnable MCP server, LangGraph pre-visit brief (Warfarin vs. Apixaban), and Temporal HITL checkpoint demos.

## Citation

If you use `agent-register` in your work, please cite:

```bibtex
@misc{oyebode2026agentregister,
  title={With a Grain of Salt: Machine Tone for Cognitive Affordance, Provenance, and Certainty Controls in Enterprise AI},
  author={Oyebode, Stephen},
  year={2026},
  howpublished={GitHub repository: https://github.com/XmplyStephen/agent-register}
}
```
