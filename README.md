# `netbox-wyesim`

Thin, read-only **NetBox v4.5–v4.8+** plugin integrating the deterministic 3-phase power failover and CSP phase-balance simulator [`wyesim`](https://github.com/rahulsanjiv-r/wyesim) directly into Rack, PowerPanel, and Site detail views.

> **Engineering & Legal Disclaimer:** `wyesim` and `netbox-wyesim` are pre-commissioning electrical planning and capacity modeling tools for informational purposes only. They do **not** constitute certified electrical engineering advice, stamped drawings, or code-compliance verification. All physical data center power changes must be reviewed and approved by a licensed Professional Engineer (PE) or Authority Having Jurisdiction (AHJ).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/rahulsanjiv-r/netbox-wyesim/v2.0.0/docs/images/rack-power-failover-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/rahulsanjiv-r/netbox-wyesim/v2.0.0/docs/images/rack-power-failover-light.png">
  <img alt="netbox-wyesim Power Failover tab on a NetBox Rack showing 3-phase N-1 breaker trip, 42U heatmap, and proposed auto-balance patching diff" src="https://raw.githubusercontent.com/rahulsanjiv-r/netbox-wyesim/v2.0.0/docs/images/rack-power-failover-light.png">
</picture>

## Key Guarantees
- **Strictly read-only:** Never mutates NetBox cabling or writes to live PDUs.
- **CSP-hardened & HTMX 2.0 safe:** Zero inline scripts, zero inline `style` attributes, conditional `csp_nonce`, zero `eval`/`new Function`, scoped CSS under `#wyesim-root`.
- **RBAC safe:** Every ORM queryset uses `.restrict(user, "view")` with `permission_redacted` warnings.
- **Air-gapped ready:** Bundles compiled `bundle.js`, `bundle.css`, and 8 offline vendor PDU profiles (`pdu_profiles.json`) inside the wheel.
- **Monochrome + red-only errors:** Pure greyscale surfaces aligned with NetBox light/dark themes; red reserved strictly for FAIL/fault/overload states.

## Installation

### Standard (`pip` / `uv`)
Install directly from GitHub (available before PyPI publication):
```bash
pip install "git+https://github.com/rahulsanjiv-r/netbox-wyesim.git@v2.0.0"
```
Or install the prebuilt wheel from GitHub Releases:
```bash
pip install https://github.com/rahulsanjiv-r/netbox-wyesim/releases/download/v2.0.0/netbox_wyesim-2.0.0-py3-none-any.whl
```
Once published to PyPI:
```bash
pip install netbox-wyesim==2.0.0
```

Enable the plugin in `configuration/plugins.py`:
```python
PLUGINS = ["netbox_wyesim"]
```

### Air-Gapped / Offline Wheelhouse
```bash
tar -xzf netbox-wyesim-wheelhouse.tar.gz
pip install --no-index --find-links ./wheelhouse netbox-wyesim
```

## How to Use

After enabling `PLUGINS = ["netbox_wyesim"]`, running `manage.py collectstatic`, and restarting NetBox:

### Where to Click in NetBox
- **Rack analysis:** Open any **Rack** detail page → click the **Power Failover** tab (or **Open Power Failover Tab** in the right-hand *Wyesim Power Failover* card). Click any feed or breaker pill to inject faults, run **Auto-Balance Preview**, test **What-If: Add Server**, or export **CSV Diff**, **JSON Audit**, and **PDF Ticket** reports.
- **Power Panel & Site roll-ups:** Open any **Power Panel** or **Site** detail page → click the **Power Failover** tab (or **Open Panel Roll-Up** / **Open Site Roll-Up** in the sidebar card) to triage multi-rack N-1 failover risk across paginated racks.
- **Sidebar overview:** Navigate to **Plugins → Wyesim Power → Rack Power Failover** to browse all racks permitted by your NetBox RBAC constraints (`dcim.view_rack`).

### How PDUs Match `pdu_profiles.json`
`netbox_wyesim/services/vendor_profiles.py` enriches NetBox PDUs against the bundled offline catalog (`netbox_wyesim/data/pdu_profiles.json`) using a 2-pass match:
1. **Pass 1 (Exact):** Case-insensitive match of the PDU's NetBox `DeviceType.slug` against a profile's `id` or any alias in `slugs`.
2. **Pass 2 (Substring):** Hyphen/underscore/space-insensitive substring match of `slugs` aliases against `DeviceType.slug`, `DeviceType.model`, and `Manufacturer.name`.

Explicit NetBox `PowerOutlet.feed_leg` values always take precedence; when `feed_leg` is blank, outlets resolve via the matched profile's `outlet_map` (by 1-based outlet index, trailing outlet number, or exact outlet name). Unmatched PDUs fall back cleanly to generic 60A hydraulic-magnetic defaults (`B1`–`B3` across `L1`/`L2`/`L3`, or `1P_AC`/`DC` per upstream feed).

Eight offline profiles are bundled out of the box: `apc-apdu11450me`, `eaton-emab23`, `raritan-px4`, `servertech-pro4x`, `vertiv-geist-gu30009l`, `legrand-pxg-3p32a`, `ocp-orv3-33kw-shelf`, and `legacy-banked-60a`.

### Adding a Custom PDU Model
- **Recommended (upstream catalog):** Add a validated PDU JSON file to `wyesim/catalog/pdus/<id>.json` (validated with `npm run catalog:validate`), optionally add `DeviceType` slug aliases in `wyesim/scripts/export-pdu-profiles.ts`, and run `./scripts/build_assets.sh` inside `netbox-wyesim` to regenerate `netbox_wyesim/data/pdu_profiles.json`.
- **Local override:** Append a profile entry (`id`, `vendor`, `model`, `slugs`, `rated_amps`, `neutral_rating_a`, `breaker_tech`, `breakers[]`, `outlet_map[]`) directly to `netbox_wyesim/data/pdu_profiles.json` and rebuild/reinstall the package.

## REST API & Keyset Pagination
- `GET /api/plugins/wyesim/racks/<pk>/topology/?include_planned=true&include_telemetry=true`
- `GET /api/plugins/wyesim/power-panels/<pk>/topology/?cursor=<pk>&limit=50`
- `GET /api/plugins/wyesim/sites/<pk>/topology/?cursor=<pk>&limit=50`

The `limit` query parameter defaults to `50` and is defensively clamped to `[1, 200]`. Responses return `total_racks`, `next_cursor`, and `has_more` for keyset pagination (`ORDER BY pk ASC`, `pk > cursor`).

## `netbox-branching` Compatibility (`X-NetBox-Branch`)
- **Browser UI:** Automatically detects the active branch from `data-netbox-branch` (populated server-side from `X-NetBox-Branch`, `request.active_branch`, session, or `?branch=`) or optional `<meta name="netbox-branch">` / `<meta name="x-netbox-branch">` tags and forwards the `X-NetBox-Branch` header on every topology and pagination fetch.
- **REST API:** Reads `X-NetBox-Branch` and records it under `source.branch` in the returned Intermediate Schema v1.0 payload (and each rack payload in roll-ups) so audit logs and PDF tickets capture the evaluated branch schema.
- **Headless CI/CD:** Pass `--branch <schema_id>` to `wyesim-cli check` (sends `X-NetBox-Branch` alongside `Bearer nbt_...` / `Token ...`).

## Local `netbox-docker` Demo
> **Warning:** `docker/docker-compose.override.yml` contains hardcoded demo superuser credentials for local evaluation only. **Never use those credentials in production.**

```bash
git clone -b release https://github.com/netbox-community/netbox-docker.git docker/netbox-docker
cp docker/docker-compose.override.yml docker/netbox-docker/
cp docker/configuration/plugins.py docker/netbox-docker/configuration/
cd docker/netbox-docker && docker compose up -d --build
docker compose exec -T netbox /opt/netbox/venv/bin/python /opt/netbox/netbox/manage.py load_wyesim_demo
```

## License & Attribution
Licensed under the **Apache License, Version 2.0** — see [LICENSE](./LICENSE) and [NOTICE](./NOTICE). Bundled hardware catalog profiles sourced from `wyesim/catalog/` are licensed under **CDLA-Permissive-2.0**.
