# Show HN Launch Draft — `netbox-wyesim`

**Title:**
`Show HN: netbox-wyesim – Read-only 3-phase power failover and phase-balance plugin for NetBox`

**First comment draft:**
> We built `netbox-wyesim` (Apache-2.0) to answer one pre-change question directly inside NetBox v4.5–v4.8+ before anyone touches a cable: *"If we add or move these servers in Rack X, does a phase leg overload, neutral overheat from SMPS 3rd harmonics, or a branch breaker cascade-trip on N-1 failover?"*
>
> Key architectural choices & trade-offs:
> - **Thin read-only plugin, zero sidecars, zero WASM rewrite:** All physics, compliance profiles (`NEC 80%`, `IEC 100%`, `BS 7671`, `IS 732`), cascading N-1 solver, CSP auto-balancer, and PDF 1.4 ticket generator live in one pure-TypeScript package (`@wyesim/core`, zero DOM/Node deps). The exact same engine compiles to a 374 KB static browser bundle for NetBox UI use and runs headless in Node.js CLI pipelines (`wyesim check --netbox-url ... --branch <schema_id>` via `X-NetBox-Branch`).
> - **Solving real NetBox power gotchas:** Separates external `CablePath`/`CableTermination` hops from internal `PowerOutlet.power_port` hops (bypassing NetBox's 1-level limit), includes 0U vertical PDUs (`position=None`) and adjacent-rack PDUs, unions direct `PowerFeed.rack` links, handles `-48V` DC feeds, enforces `.restrict(request.user, 'view')` on every queryset, and ships offline vendor PDU profiles for air-gapped installs.
> - **Strict CSP & HTMX 2.0 hygiene:** Direct DOM mount under `#wyesim-root` (no Tailwind Preflight, no iframe), conditional `csp_nonce`, stripped Zod v4 `new Function` probe (zero `eval`), and idempotent HTMX mount/unmount lifecycle.
> - **Scope boundary:** Strictly read-only — it outputs JSON audit logs (with FIPS 180-4 SHA-256 input hash), technician CSV patching diff plans, and ITIL-ready PDF change tickets. Never mutates NetBox cabling or pushes to live PDUs.
>
> *Disclaimer: pre-commissioning planning and educational tool only; all physical data center power changes must be reviewed by a licensed PE/AHJ.*
>
> Quickstart demo: `docker compose up -d --build` + `manage.py load_wyesim_demo` (loads a 42U dual-PDU 3-phase rack with an intentional N-1 trip and SPOF switch).

## Pre-Launch Checklist
- [ ] Push `wyesim` (`@wyesim/core` + `@wyesim/netbox-ui`) and `netbox-wyesim` (`v1.0.0`) to GitHub
- [ ] Confirm GitHub Actions matrix (`v4.5`, `v4.6`, `v4.7`) + CodeQL + Release Wheelhouse green
- [ ] Submit `catalog/netbox_plugin_catalog_entry.json` PR to `netbox-community/netbox-plugin-catalog`
- [ ] Verify demo GIF / screenshot linked cleanly at top of README
- [ ] Be available to answer electrical physics and NetBox ORM questions for 3–4 hours after posting
