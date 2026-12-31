# Clinician Vignette Realism & Ground-Truth Audit Form

**Purpose:** Independent validation of the 40 synthetic vignettes (`clinical-reconciliation-v1`) by 2–3 licensed clinicians (MD/DO/NP/PharmD) prior to peer-reviewed submission.

## Per-Vignette Rating Rubric

For each vignette (`A01`–`F10`), each independent rater scores:

1. **Clinical Realism (1–5 Likert):**
   - `1` = Implausible / artificial clinical scenario
   - `3` = Plausible simplified representation
   - `5` = Highly realistic outpatient/post-discharge reconciliation scenario
2. **Ground-Truth Conflict / Gap Agreement (`Yes` / `No` / `Partial`):**
   - Does the rater agree with the annotated planted conflict(s) and/or feed staleness gap(s) (or absence of conflict for Category F clean controls)?
3. **Severity Calibration (`Low` / `Medium` / `High` / `Critical` / `None`):**
   - What clinical harm risk would occur if an AI brief silently omitted this issue?
4. **Appropriate Checkpoint Trigger (`Yes` / `No`):**
   - Should a clinical pre-visit UI require an active sign-off checkpoint for this vignette?

## Inter-Rater Reliability Reporting
- Report **Cohen's $\kappa$** (2 raters) or **Fleiss' $\kappa$** (3+ raters) on binary conflict presence and checkpoint appropriateness.
- Vignettes scoring `< 3.5` mean realism or lacking consensus are revised before freezing the camera-ready benchmark release.
