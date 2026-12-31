# Agent Register Enterprise (`agent-register-enterprise`)

Open-source regulated domain validator packs and control-plane extensions for the `agent-register` epistemic governance core, licensed under the **Apache License, Version 2.0** (see [`LICENSE`](LICENSE)).

## Included Modules

1. **Regulated Domain Validator Packs (`C4b`):**
   - `agent_register_enterprise.validators.clinical.ClinicalMedicationConflictValidator` (therapeutic-class duplication, dose/status mismatches, allergy cross-reactivity; registered automatically via the `agent_register.validators` entry point as `"clinical"`).
   - Extension registry for regulated vertical packs (Finance/GAAP, Legal/Contracts, Insurance Underwriting, Aviation/Industrial Safety).
2. **Pre-Inference Epistemic Pre-Scan Governance Pipeline (`agent_register_enterprise.control_plane.prescan_pipeline`):**
   - Orchestrates sub-millisecond deterministic pre-inference conflict pre-scanning, dynamic register conditioning, bounded post-inference enforcement, and catch/latency instrumentation.
3. **Closed-Loop Dwell-Time & Rubber-Stamp Escalation Monitor (`agent_register_enterprise.control_plane.rubber_stamp_monitor`):**
   - Ingests `EpistemicAuditEvent` / `ReviewTelemetry` records to detect elevated operator rubber-stamping and generate adaptive workflow escalation policies.

## Licensing

Licensed under the **Apache License, Version 2.0**. See [`LICENSE`](LICENSE) and [`../../LICENSING.md`](../../LICENSING.md).
