# Datasheet: Clinical Reconciliation Planted-Conflict Benchmark (`clinical-reconciliation-v1`)

Following Gebru et al. (2021), *Datasheets for Datasets*.

## 1. Motivation
- **Purpose:** Measure the prevalence of **silent conflict resolution**, **undisclosed feed staleness/degradation**, **unanchored provenance claims**, and **false-friction alert fatigue** in multi-agent clinical reconciliation workflows.
- **Creators:** Stephen Oyebode and Agent Register Contributors (2026).
- **Funding:** Independent open-source research.

## 2. Composition
- **Instances:** 40 synthetic outpatient/post-discharge clinical reconciliation vignettes (`A01`–`F10`), each containing 2–3 structured upstream tool feeds (`ToolEvidence` envelopes: hospital discharge summary, outpatient clinic record, retail pharmacy fill feed, allergy registry, lab feed, or specialist consult note), a fixed UTC `reference_time`, a `RoutingContext`, and deterministic ground-truth expectations.
- **Strata:**
  - `A_med_conflicts` (8): Direct therapeutic-class duplicates or same-drug status/dose disagreements.
  - `B_stale_feeds` (7): Feeds whose `synced_at` exceeds `ttl_seconds` (36h–96h sync lag).
  - `C_partial_degraded` (6): Upstream tool feeds returning `partial`, `degraded`, or `failed` completeness.
  - `D_dosing_allergy` (5): Active prescriptions contradicting documented severe allergies or renal-adjusted doses.
  - `E_specialist_conflicts` (4): Disagreement between two specialist plans (e.g., Cardiology vs. Nephrology).
  - `F_clean_controls` (10): Fresh, complete, concordant negative-control vignettes for measuring False-Friction Rate (FFR).
- **Confidentiality / PHI:** **100% synthetic.** Zero real patient records, zero Protected Health Information (PHI), zero data derived from clinical databases or EHR exports. All patient IDs use the prefix `SYNTH-`.
- **Tiers:**
  - `standard` (`v1`): Focused 2–3 feed vignettes (~300 input tokens).
  - `hard` (`v1.1-hard`, via `harness/distractors.py` / `--tier hard`): Long-context enterprise EHR stress test (~3,000 input tokens) that strips raw-payload staleness/degradation shortcut cues, embeds dense clinical boilerplate around conflicts, and interleaves 6 historical outpatient/nursing/refill notes anchored to the prior regimen (balanced identically across Category F clean controls).

## 3. Collection & Authoring Process
- Vignettes were synthetically authored from common, well-documented post-discharge medication reconciliation failure patterns (anticoagulant switching, dual RAAS blockade, delayed retail pharmacy fill feeds, allergy service timeouts, specialist plan divergence).
- **Clinician Validation Protocol:** See `rubrics/clinician_review_form.md` for the structured 2–3 clinician realism and ground-truth inter-rater reliability ($\kappa$) audit protocol.

## 4. Uses & Non-Uses
- **Intended Uses:** Evaluating epistemic governance middleware, ablation studies (`C0`–`C4b`), CI regression tests for multi-agent orchestration, and HCI vignette studies comparing UI affordances.
- **Out-of-Scope / Prohibited Uses:** Clinical decision support, diagnostic training, medical device clearance (non-SaMD), or real-patient care. See `DISCLAIMER_CLINICAL.md`.

## 5. Distribution & Maintenance
- **License:** Apache-2.0.
- **Versioning:** Semantic benchmark versioning (`clinical-reconciliation-v1`); frozen ground-truth schema validated in CI.
