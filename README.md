# `netbox-wyesim`

Thin, read-only **NetBox v4.5–v4.8+** plugin integrating the deterministic 3-phase power failover and CSP phase-balance simulator [`wyesim`](https://github.com/rahulsanjiv-r/wyesim) directly into Rack, PowerPanel, and Site detail views.

> **Engineering & Legal Disclaimer:** `wyesim` and `netbox-wyesim` are pre-commissioning electrical planning and capacity modeling tools for informational purposes only. They do **not** constitute certified electrical engineering advice, stamped drawings, or code-compliance verification. All physical data center power changes must be reviewed and approved by a licensed Professional Engineer (PE) or Authority Having Jurisdiction (AHJ).

## Key Guarantees
- **Strictly read-only:** Never mutates NetBox cabling or writes to live PDUs.
- **CSP-hardened & HTMX 2.0 safe:** Zero inline scripts, zero inline `style` attributes, conditional `csp_nonce`, zero `eval`/`new Function`, scoped CSS under `#wyesim-root`.
- **RBAC safe:** Every ORM queryset uses `.restrict(user, "view")` with `permission_redacted` warnings.
- **Air-gapped ready:** Bundles compiled `bundle.js`, `bundle.css`, and 8 offline vendor PDU profiles (`pdu_profiles.json`) inside the wheel.
- **Monochrome + red-only errors:** Pure greyscale surfaces aligned with NetBox light/dark themes; red reserved strictly for FAIL/fault/overload states.

## Installation

### Standard (`pip` / `uv`)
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
