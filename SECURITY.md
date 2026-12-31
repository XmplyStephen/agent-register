# Security Policy

## Scope & Threat Model
`agent-register` is an epistemic governance and provenance middleware layer. It is **not** a substitute for authentication (RBAC/ABAC), transport encryption, secret management, or PII/PHI Data Loss Prevention (DLP).

Security-relevant issues within scope of this repository include:
- Provenance-link spoofing or bypasses in `agent_register.validators.provenance`
- Policy-routing bypasses that downgrade `high`-stakes workflows to frictionless delivery
- Unsafe YAML/JSON deserialization or injection vulnerabilities in policy or scenario loaders
- XSS or unsafe rendering of untrusted agent text in `packages/ui-react`

## Reporting a Vulnerability
Please do **not** open a public GitHub issue for security vulnerabilities. Report vulnerabilities privately to the maintainers with reproduction steps and affected commit/version. We aim to acknowledge reports within 72 hours.
