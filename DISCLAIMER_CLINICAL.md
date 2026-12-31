# Clinical & Research Disclaimer

**Not a Medical Device.** `agent-register`, its clinical validator pack (`agent_register.validators.clinical`), the `@agent-register/ui` reference viewer, and the `clinical-reconciliation` benchmark are provided **solely for software engineering, governance architecture, and academic research purposes**. None of the software, drug interaction tables, or workflows in this repository constitute Software as a Medical Device (SaMD), clinical decision support cleared by the FDA or any other regulatory body, or medical advice.

**100% Synthetic Vignettes (Zero PHI).** All clinical records, patient profiles, discharge summaries, medication lists, laboratory values, and pharmacy fill feeds in `benchmarks/clinical-reconciliation/` and `examples/` are **entirely fictional and synthetically authored**. They contain zero Protected Health Information (PHI), zero data derived from real patients, and any resemblance to real individuals is purely coincidental.

**Production Clinical Deployments.** Organizations adapting this architecture for clinical settings must:
1. Replace the sample `drug_classes.yaml` table with a licensed, clinically curated, and regularly updated pharmacology knowledge base (e.g., RxNorm / First Databank / Medi-Span).
2. Complete applicable clinical safety validation, regulatory review, HIPAA security review, and human-factors testing prior to any patient-facing or clinician-facing use.
