# `netbox-wyesim`

Thin, read-only **NetBox v4.5–v4.8+** plugin integrating the deterministic 3-phase power failover and CSP phase-balance simulator [`wyesim`](https://github.com/rahulsanjiv-r/wyesim) directly into Rack detail views.

> **Engineering & Legal Disclaimer:** `wyesim` and `netbox-wyesim` are pre-commissioning electrical planning and capacity modeling tools for informational purposes only. They do **not** constitute certified electrical engineering advice, stamped drawings, or code-compliance verification. All physical data center power changes must be reviewed and approved by a licensed Professional Engineer (PE) or Authority Having Jurisdiction (AHJ).

## Architecture & Planning Docs
- Engineering Specification (v2.0): [`../SPEC.md`](../SPEC.md)
- Gap Audit (12 verified items): [`../GAP_AUDIT.md`](../GAP_AUDIT.md)
- Phased Master Plan: [`../MASTER_PLAN.md`](../MASTER_PLAN.md)

## Status
Repository initialized and ready for **Phase 1 (v0.1)** implementation once **Phase 0** (`@wyesim/core` extraction, compliance profiles, Intermediate Schema v1.0, and `fast-check` PBT tests) completes.

## License
Licensed under the **Apache License, Version 2.0** — see [LICENSE](./LICENSE). Hardware catalog profiles sourced from `wyesim/catalog/` are licensed under **CDLA-Permissive-2.0**.
