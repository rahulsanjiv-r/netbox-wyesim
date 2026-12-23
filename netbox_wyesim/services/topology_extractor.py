"""RBAC-safe recursive NetBox power topology extractor emitting Intermediate Schema v1.0.

Key guarantees:
- Calls `.restrict(user, 'view')` on every ORM queryset (no data leakage, no 403 crash).
- Separates external cable hops (`Cable` / `CablePath` / multi-termination lists) from
  internal PDU hops (`PowerOutlet.power_port`), bypassing NetBox's 1-level limit.
- Includes 0U vertical PDUs (`position=None`) and adjacent-rack cabled PDUs.
- Unions direct `PowerFeed.rack` assignments with cable-discovered feeds.
- Handles negative DC voltages (`abs(voltage)`), missing `PowerOutlet.power_port`
  (single-inlet fallback), modular line cards, and unmodeled/orphaned nodes cleanly.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Protocol

from .telemetry_ingestor import extract_pdu_telemetry
from .vendor_profiles import lookup_outlet_mapping, match_pdu_profile

DEFAULT_PLUGIN_SETTINGS: dict[str, Any] = {
    "default_compliance_profile": "NEC_80",
    "default_fallback_watts": 300,
    "default_power_factor": 0.95,
    "default_ambient_temp_c": 35.0,
    "max_pdu_cascade_depth": 8,
    "default_thd_percent": 15.0,
    "include_planned_default": True,
}

_EXCLUDED_STATUSES = {"offline", "decommissioning", "decommissioned", "inventory", "failed"}
_ALLOWED_PLUGS = {"C13", "C15", "C19", "C21"}


class NetBoxOrmAdapter(Protocol):
    """Abstraction allowing full unit testing without importing live NetBox models."""

    def get_netbox_version(self) -> str: ...
    def get_rack_devices(self, rack: Any, user: Any) -> list[Any]: ...
    def get_rack_power_feeds(self, rack: Any, user: Any) -> list[Any]: ...
    def get_power_panel_racks(self, power_panel: Any, user: Any) -> list[Any]: ...
    def get_site_racks(self, site: Any, user: Any) -> list[Any]: ...
    def get_power_ports_for_device(self, device: Any, user: Any) -> list[Any]: ...
    def get_power_outlets_for_device(self, device: Any, user: Any) -> list[Any]: ...
    def get_modules_for_device(self, device: Any, user: Any) -> list[Any]: ...
    def get_connected_endpoints(self, component: Any, user: Any) -> tuple[list[Any], bool]: ...
    def is_pdu_device(self, device: Any, outlets: list[Any]) -> bool: ...
    def get_device_config_context(self, device: Any) -> dict[str, Any]: ...


class LiveNetBoxOrmAdapter:
    """Production adapter querying NetBox dcim models with `.restrict(user, 'view')`."""

    def get_netbox_version(self) -> str:
        from django.conf import settings

        release = getattr(settings, "RELEASE", None)
        return str(getattr(release, "version", "4.5.0"))

    def get_rack_devices(self, rack: Any, user: Any) -> list[Any]:
        from dcim.models import Device

        # Intentionally does NOT filter position__isnull=False so 0U vertical PDUs are included.
        qs = (
            Device.objects.restrict(user, "view")
            .filter(rack=rack)
            .select_related("device_type", "device_type__manufacturer", "role", "site")
            .prefetch_related("powerports", "poweroutlets", "modules")
        )
        return list(qs)

    def get_rack_power_feeds(self, rack: Any, user: Any) -> list[Any]:
        from dcim.models import PowerFeed

        qs = (
            PowerFeed.objects.restrict(user, "view").filter(rack=rack).select_related("power_panel")
        )
        return list(qs)

    def get_power_panel_racks(self, power_panel: Any, user: Any) -> list[Any]:
        from dcim.models import PowerFeed, Rack

        feed_rack_ids = (
            PowerFeed.objects.restrict(user, "view")
            .filter(power_panel=power_panel, rack__isnull=False)
            .values_list("rack_id", flat=True)
            .distinct()
        )
        return list(
            Rack.objects.restrict(user, "view")
            .filter(pk__in=list(feed_rack_ids))
            .select_related("site")
        )

    def get_site_racks(self, site: Any, user: Any) -> list[Any]:
        from dcim.models import Rack

        return list(Rack.objects.restrict(user, "view").filter(site=site).select_related("site"))

    def get_power_ports_for_device(self, device: Any, user: Any) -> list[Any]:
        from dcim.models import PowerPort

        return list(
            PowerPort.objects.restrict(user, "view").filter(device=device).select_related("cable")
        )

    def get_power_outlets_for_device(self, device: Any, user: Any) -> list[Any]:
        from dcim.models import PowerOutlet

        return list(
            PowerOutlet.objects.restrict(user, "view")
            .filter(device=device)
            .select_related("power_port", "cable")
        )

    def get_modules_for_device(self, device: Any, user: Any) -> list[Any]:
        from dcim.models import Module

        return list(
            Module.objects.restrict(user, "view")
            .filter(device=device)
            .select_related("module_type")
        )

    def _is_visible(self, obj: Any, user: Any) -> bool:
        model_cls = obj.__class__
        if hasattr(model_cls.objects, "restrict"):
            return model_cls.objects.restrict(user, "view").filter(pk=obj.pk).exists()
        return True

    def get_connected_endpoints(self, component: Any, user: Any) -> tuple[list[Any], bool]:
        """Resolve multi-termination Cable / CablePath endpoints safely under RBAC."""
        raw_endpoints: list[Any] = []
        redacted = False

        # Prefer NetBox's computed connected_endpoints when present, then fall back to cable ends.
        connected = getattr(component, "connected_endpoints", None)
        if connected:
            raw_endpoints.extend(list(connected))
        else:
            cable = getattr(component, "cable", None)
            if cable is not None:
                a_terms = list(getattr(cable, "a_terminations", []) or [])
                b_terms = list(getattr(cable, "b_terminations", []) or [])
                in_a = any(
                    t.pk == component.pk and t.__class__ == component.__class__ for t in a_terms
                )
                other = b_terms if in_a else a_terms
                raw_endpoints.extend(other)

        visible: list[Any] = []
        for ep in raw_endpoints:
            if ep is None:
                continue
            if self._is_visible(ep, user):
                visible.append(ep)
            else:
                redacted = True
        return visible, redacted

    def is_pdu_device(self, device: Any, outlets: list[Any]) -> bool:
        if outlets:
            return True
        role_slug = str(getattr(getattr(device, "role", None), "slug", "")).lower()
        return "pdu" in role_slug or "power" in role_slug

    def get_device_config_context(self, device: Any) -> dict[str, Any]:
        getter = getattr(device, "get_config_context", None)
        if callable(getter):
            ctx = getter()
            return ctx if isinstance(ctx, dict) else {}
        ctx = getattr(device, "config_context", None)
        return ctx if isinstance(ctx, dict) else {}


def _normalize_status(raw: Any) -> str:
    val = str(raw or "active").strip().lower()
    if val in {"active", "planned", "offline", "decommissioning"}:
        return val
    if val == "decommissioned":
        return "decommissioning"
    return "active"


def _status_allowed(status: str, include_planned: bool) -> bool:
    if status in _EXCLUDED_STATUSES:
        return False
    if status == "planned":
        return include_planned
    return True


def _custom_fields(obj: Any) -> dict[str, Any]:
    cf = getattr(obj, "custom_field_data", None)
    if isinstance(cf, dict):
        return cf
    cf2 = getattr(obj, "custom_fields", None)
    return cf2 if isinstance(cf2, dict) else {}


def _infer_feed_topology(feed: Any) -> tuple[str, str, str]:
    """Return (supply, topology, topology_source)."""
    supply = str(getattr(feed, "supply", "ac") or "ac").strip().upper()
    if supply == "DC":
        return "DC", "DC", "explicit"

    cf = _custom_fields(feed)
    panel = getattr(feed, "power_panel", None)
    panel_cf = _custom_fields(panel) if panel is not None else {}
    explicit = cf.get("wyesim_topology") or panel_cf.get("wyesim_topology")
    if isinstance(explicit, str):
        norm = explicit.strip().upper()
        if norm in {"3P_WYE", "3P_DELTA", "1P_AC", "DC"}:
            return ("DC" if norm == "DC" else "AC"), norm, "explicit"

    phase = str(getattr(feed, "phase", "three-phase") or "three-phase").strip().lower()
    voltage = abs(float(getattr(feed, "voltage", 415) or 415))
    if "single" in phase or phase in {"1p", "1-phase"}:
        return "AC", "1P_AC", "inferred"
    if 190 <= voltage <= 250:
        return "AC", "3P_DELTA", "inferred"
    return "AC", "3P_WYE", "inferred"


def _infer_feed_group(feed: Any, idx: int) -> str:
    cf = _custom_fields(feed)
    explicit = cf.get("wyesim_feed_group") or cf.get("feed_group")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip().upper()
    name = f"{getattr(feed, 'name', '')} {getattr(getattr(feed, 'power_panel', None), 'name', '')}".upper()
    for token, group in (
        ("FEED-C", "C"),
        ("FEED C", "C"),
        ("PANEL-C", "C"),
        ("PANEL C", "C"),
        ("FEED-B", "B"),
        ("FEED B", "B"),
        ("PANEL-B", "B"),
        ("PANEL B", "B"),
        ("FEED-A", "A"),
        ("FEED A", "A"),
        ("PANEL-A", "A"),
        ("PANEL A", "A"),
    ):
        if token in name:
            return group
    if name.endswith("-C") or name.endswith(" C"):
        return "C"
    if name.endswith("-B") or name.endswith(" B"):
        return "B"
    if name.endswith("-A") or name.endswith(" A"):
        return "A"
    return ("A", "B", "C")[idx % 3]


def _map_feed_leg(raw_leg: str | None, topology: str) -> str:
    if topology == "DC":
        return "DC"
    norm = (raw_leg or "").strip().upper()
    if norm in {"L1", "L2", "L3", "L12", "L23", "L31"}:
        return norm
    if topology == "3P_DELTA":
        return {"A": "L12", "B": "L23", "C": "L31"}.get(norm, "L12")
    if topology == "1P_AC":
        return "L1"
    return {"A": "L1", "B": "L2", "C": "L3"}.get(norm, "L1")


def _extract_plug_type(port: Any) -> str | None:
    raw = str(getattr(port, "type", "") or "").upper()
    for token, plug in (
        ("C22", "C21"),
        ("C21", "C21"),
        ("C20", "C19"),
        ("C19", "C19"),
        ("C16", "C15"),
        ("C15", "C15"),
        ("C14", "C13"),
        ("C13", "C13"),
    ):
        if token in raw:
            return plug
    return None


def _extract_socket_type(outlet: Any) -> str:
    raw = str(getattr(outlet, "type", "") or "").upper()
    for sock in ("C21", "C19", "C15", "C13"):
        if sock in raw:
            return sock
    return "C13/C15/C19/C21"


def _is_power_feed(obj: Any) -> bool:
    model_name = getattr(getattr(obj, "_meta", None), "model_name", "")
    return model_name == "powerfeed" or obj.__class__.__name__.lower() == "powerfeed"


def _is_power_outlet(obj: Any) -> bool:
    model_name = getattr(getattr(obj, "_meta", None), "model_name", "")
    return model_name == "poweroutlet" or obj.__class__.__name__.lower() == "poweroutlet"


def _aggregate_module_draw(
    device: Any,
    modules: Iterable[Any],
    warnings: list[dict[str, Any]],
) -> float:
    total = 0.0
    unmodeled_modules = 0
    for mod in modules:
        cf = _custom_fields(mod)
        mod_type = getattr(mod, "module_type", None)
        mt_cf = _custom_fields(mod_type) if mod_type is not None else {}
        val = (
            cf.get("wyesim_draw_w")
            or cf.get("power_draw_w")
            or mt_cf.get("wyesim_draw_w")
            or mt_cf.get("power_draw_w")
        )
        if isinstance(val, (int, float)) and val >= 0:
            total += float(val)
        else:
            unmodeled_modules += 1

    if unmodeled_modules > 0:
        warnings.append(
            {
                "code": "modular_linecard_unmodeled",
                "severity": "info",
                "node_id": f"dev-{device.pk}",
                "message": (
                    f"Device {device.name} has {unmodeled_modules} installed module(s) "
                    "without wyesim_draw_w metadata; line-card draw may be under-reported."
                ),
            }
        )
    return total


def _resolve_port_draw(
    port: Any,
    device: Any,
    device_ctx: dict[str, Any],
    fallback_watts: float,
    port_count: int,
) -> tuple[float, str]:
    allocated = getattr(port, "allocated_draw", None)
    if allocated is not None and float(allocated) >= 0:
        return float(allocated), "allocated_draw"

    maximum = getattr(port, "maximum_draw", None)
    if maximum is not None and float(maximum) >= 0:
        return float(maximum), "maximum_draw"

    wyesim_ctx = device_ctx.get("wyesim", {}) if isinstance(device_ctx, dict) else {}
    ctx_draw = wyesim_ctx.get("draw_w") if isinstance(wyesim_ctx, dict) else None
    if isinstance(ctx_draw, (int, float)) and ctx_draw >= 0:
        return float(ctx_draw) / max(1, port_count), "config_context"

    cf = _custom_fields(device)
    cf_draw = cf.get("wyesim_draw_w")
    if isinstance(cf_draw, (int, float)) and cf_draw >= 0:
        return float(cf_draw) / max(1, port_count), "catalog_match"

    return float(fallback_watts), "fallback_assumption"


def _add_warning_once(
    warnings: list[dict[str, Any]],
    seen: set[tuple[str, str]],
    code: str,
    severity: str,
    message: str,
    node_id: str | None = None,
) -> None:
    key = (code, node_id or message)
    if key in seen:
        return
    seen.add(key)
    entry: dict[str, Any] = {"code": code, "severity": severity, "message": message}
    if node_id:
        entry["node_id"] = node_id
    warnings.append(entry)


def extract_rack_topology(
    rack: Any,
    user: Any,
    *,
    include_planned: bool = True,
    include_telemetry: bool = True,
    plugin_settings: dict[str, Any] | None = None,
    orm: NetBoxOrmAdapter | None = None,
) -> dict[str, Any]:
    """Extract a NetBox rack power graph into Intermediate Schema v1.0."""
    adapter: NetBoxOrmAdapter = orm if orm is not None else LiveNetBoxOrmAdapter()
    cfg = {**DEFAULT_PLUGIN_SETTINGS, **(plugin_settings or {})}
    max_depth = int(cfg["max_pdu_cascade_depth"])
    default_pf = float(cfg["default_power_factor"])
    default_thd = float(cfg["default_thd_percent"]) / 100.0
    fallback_watts = float(cfg["default_fallback_watts"])
    compliance_profile = str(cfg["default_compliance_profile"])
    ambient_temp_c = float(cfg["default_ambient_temp_c"])

    warnings: list[dict[str, Any]] = []
    advisories: list[dict[str, Any]] = []
    unmodeled_nodes: list[dict[str, Any]] = []
    warn_seen: set[tuple[str, str]] = set()

    # 1. Seed direct PowerFeeds assigned to rack
    feed_objs: dict[Any, Any] = {}
    for feed in adapter.get_rack_power_feeds(rack, user):
        if _status_allowed(_normalize_status(getattr(feed, "status", "active")), include_planned):
            feed_objs[feed.pk] = feed

    # 2. Seed all racked devices (including 0U vertical PDUs with position=None)
    all_rack_devices = adapter.get_rack_devices(rack, user)
    pdu_objs: dict[Any, Any] = {}
    server_objs: list[Any] = []
    device_outlets_cache: dict[Any, list[Any]] = {}
    device_ports_cache: dict[Any, list[Any]] = {}

    for dev in all_rack_devices:
        status = _normalize_status(getattr(dev, "status", "active"))
        if not _status_allowed(status, include_planned):
            continue
        outlets = adapter.get_power_outlets_for_device(dev, user)
        ports = adapter.get_power_ports_for_device(dev, user)
        device_outlets_cache[dev.pk] = outlets
        device_ports_cache[dev.pk] = ports
        if adapter.is_pdu_device(dev, outlets):
            pdu_objs[dev.pk] = dev
        else:
            server_objs.append(dev)

    # 3. Walk upstream from servers & PDUs to discover adjacent-rack PDUs and cabled feeds
    pdu_upstream_info: dict[Any, dict[str, Any]] = {}
    visited_pdus: set[Any] = set()

    def trace_upstream_pdu(pdu_dev: Any, depth: int = 0) -> None:
        if pdu_dev.pk in visited_pdus:
            return
        if depth >= max_depth:
            _add_warning_once(
                warnings,
                warn_seen,
                "pdu_cascade_depth_limit",
                "warning",
                f"PDU {pdu_dev.name} reached max_pdu_cascade_depth={max_depth}; upstream stopped.",
                f"pdu-{pdu_dev.pk}",
            )
            return
        visited_pdus.add(pdu_dev.pk)

        ports = device_ports_cache.get(pdu_dev.pk)
        if ports is None:
            ports = adapter.get_power_ports_for_device(pdu_dev, user)
            device_ports_cache[pdu_dev.pk] = ports
        outlets = device_outlets_cache.get(pdu_dev.pk)
        if outlets is None:
            outlets = adapter.get_power_outlets_for_device(pdu_dev, user)
            device_outlets_cache[pdu_dev.pk] = outlets

        if (
            outlets
            and len(ports) == 1
            and any(getattr(o, "power_port", None) is None for o in outlets)
        ):
            _add_warning_once(
                warnings,
                warn_seen,
                "unmapped_internal_power_port",
                "warning",
                (
                    f"PDU {pdu_dev.name} has outlet(s) without PowerOutlet.power_port; "
                    f"falling back to sole inlet {ports[0].name}."
                ),
                f"pdu-{pdu_dev.pk}",
            )

        upstream_found = False
        for port in ports:
            endpoints, redacted = adapter.get_connected_endpoints(port, user)
            if redacted:
                _add_warning_once(
                    warnings,
                    warn_seen,
                    "permission_redacted",
                    "warning",
                    f"Upstream connection for PDU {pdu_dev.name} was redacted due to RBAC.",
                    f"pdu-{pdu_dev.pk}",
                )
            for ep in endpoints:
                if _is_power_feed(ep):
                    feed_objs[ep.pk] = ep
                    pdu_upstream_info[pdu_dev.pk] = {
                        "upstream_type": "feed",
                        "upstream_id": f"feed-{ep.pk}",
                        "upstream_outlet_name": None,
                        "upstream_breaker_id": None,
                    }
                    upstream_found = True
                    break
                if _is_power_outlet(ep):
                    parent_pdu = ep.device
                    if parent_pdu.pk == pdu_dev.pk:
                        _add_warning_once(
                            warnings,
                            warn_seen,
                            "pdu_cascade_cycle",
                            "error",
                            f"Self-loop detected on PDU {pdu_dev.name}.",
                            f"pdu-{pdu_dev.pk}",
                        )
                        continue
                    pdu_objs[parent_pdu.pk] = parent_pdu
                    pdu_upstream_info[pdu_dev.pk] = {
                        "upstream_type": "pdu",
                        "upstream_id": f"pdu-{parent_pdu.pk}",
                        "upstream_outlet_name": getattr(ep, "name", None),
                        "upstream_breaker_id": None,  # Populated once parent profile resolves
                        "upstream_outlet_obj": ep,
                    }
                    upstream_found = True
                    trace_upstream_pdu(parent_pdu, depth + 1)
                    break
            if upstream_found:
                break

        if not upstream_found:
            pdu_upstream_info[pdu_dev.pk] = {
                "upstream_type": "virtual",
                "upstream_id": None,
                "upstream_outlet_name": None,
                "upstream_breaker_id": None,
            }

    # Discover adjacent-rack PDUs from server power ports first
    server_psu_links: dict[tuple[Any, Any], tuple[Any | None, Any | None]] = {}
    for dev in server_objs:
        ports = device_ports_cache.get(dev.pk, [])
        for port in ports:
            endpoints, redacted = adapter.get_connected_endpoints(port, user)
            if redacted:
                _add_warning_once(
                    warnings,
                    warn_seen,
                    "permission_redacted",
                    "warning",
                    f"Power connection for {dev.name}/{port.name} was redacted due to RBAC.",
                    f"dev-{dev.pk}",
                )
            matched_pdu = None
            matched_outlet = None
            for ep in endpoints:
                if _is_power_outlet(ep):
                    matched_pdu = ep.device
                    matched_outlet = ep
                    pdu_objs[matched_pdu.pk] = matched_pdu
                    break
            server_psu_links[(dev.pk, port.pk)] = (matched_pdu, matched_outlet)

    for pdu_dev in list(pdu_objs.values()):
        trace_upstream_pdu(pdu_dev, 0)

    # 4. Serialize Feeds
    feeds_json: list[dict[str, Any]] = []
    feed_topology_map: dict[str, str] = {}
    for idx, feed in enumerate(sorted(feed_objs.values(), key=lambda f: str(f.pk))):
        supply, topology, topo_source = _infer_feed_topology(feed)
        feed_id = f"feed-{feed.pk}"
        feed_topology_map[feed_id] = topology
        panel = getattr(feed, "power_panel", None)
        panel_name = f"{panel.name} / " if panel is not None else ""
        voltage_v = abs(float(getattr(feed, "voltage", 415) or 415))
        amperage_a = max(1.0, float(getattr(feed, "amperage", 32) or 32))
        max_util = float(getattr(feed, "max_utilization", 80) or 80)
        cf = _custom_fields(feed)
        ts_raw = str(cf.get("transfer_switch_type", "")).upper()
        feed_entry: dict[str, Any] = {
            "id": feed_id,
            "name": f"{panel_name}{feed.name}",
            "supply": supply,
            "topology": topology,
            "topology_source": topo_source,
            "voltage_v": voltage_v,
            "amperage_a": amperage_a,
            "neutral_rating_a": float(cf.get("neutral_rating_a", amperage_a)),
            "max_utilization_pct": max(1.0, min(100.0, max_util)),
            "feed_group": _infer_feed_group(feed, idx),
            "status": _normalize_status(getattr(feed, "status", "active")),
        }
        if ts_raw in {"ATS", "STS", "NONE"}:
            feed_entry["transfer_switch_type"] = ts_raw
        feeds_json.append(feed_entry)

    # Helper to determine root feed topology for a PDU (cycle-safe)
    def resolve_pdu_topology(pdu_pk: Any) -> str:
        seen_ids: set[Any] = set()
        curr: Any = pdu_pk
        while curr in pdu_upstream_info and curr not in seen_ids:
            seen_ids.add(curr)
            info = pdu_upstream_info[curr]
            if info["upstream_type"] == "feed" and info["upstream_id"] in feed_topology_map:
                return feed_topology_map[info["upstream_id"]]
            if info["upstream_type"] == "pdu" and info["upstream_id"]:
                try:
                    parent_pk = int(str(info["upstream_id"]).removeprefix("pdu-"))
                except ValueError:
                    parent_pk = str(info["upstream_id"]).removeprefix("pdu-")
                curr = parent_pk
            else:
                break
        return "3P_WYE"

    # 5. Serialize PDUs (with vendor profile enrichment when feed_leg is blank)
    pdus_json: list[dict[str, Any]] = []
    telemetry_json: list[dict[str, Any]] = []
    pdu_outlet_lookup: dict[tuple[Any, str], tuple[str, str | None]] = {}
    pdu_profile_map: dict[Any, dict[str, Any] | None] = {}

    for pdu_dev in sorted(pdu_objs.values(), key=lambda d: str(d.pk)):
        dt = getattr(pdu_dev, "device_type", None)
        vendor_name = getattr(getattr(dt, "manufacturer", None), "name", None) if dt else None
        profile = match_pdu_profile(
            slug=getattr(dt, "slug", None) if dt else None,
            model=getattr(dt, "model", None) if dt else None,
            vendor=vendor_name,
        )
        pdu_profile_map[pdu_dev.pk] = profile
        topology = resolve_pdu_topology(pdu_dev.pk)
        outlets = device_outlets_cache.get(pdu_dev.pk, [])
        up = pdu_upstream_info.get(
            pdu_dev.pk,
            {
                "upstream_type": "virtual",
                "upstream_id": None,
                "upstream_outlet_name": None,
                "upstream_breaker_id": None,
            },
        )

        rated_amps = float(profile["rated_amps"]) if profile else 60.0
        neutral_amps = float(profile["neutral_rating_a"]) if profile else rated_amps
        breaker_tech = str(profile["breaker_tech"]) if profile else "hydraulic-magnetic"

        breakers_json: list[dict[str, Any]] = []
        if profile:
            for br in profile["breakers"]:
                breakers_json.append(
                    {
                        "id": str(br["id"]),
                        "leg": _map_feed_leg(str(br["leg"]), topology),
                        "rating_a": float(br["rating_a"]),
                    }
                )
        else:
            legs = (
                ("DC",)
                if topology == "DC"
                else (("L1",) if topology == "1P_AC" else ("L1", "L2", "L3"))
            )
            for i, leg in enumerate(legs, start=1):
                breakers_json.append(
                    {
                        "id": f"B{i}",
                        "leg": _map_feed_leg(leg, topology),
                        "rating_a": min(rated_amps, 20.0),
                    }
                )

        outlets_json: list[dict[str, Any]] = []
        for idx, outlet in enumerate(outlets, start=1):
            raw_leg = getattr(outlet, "feed_leg", None)
            mapped_info = lookup_outlet_mapping(profile, outlet.name, idx)
            if raw_leg:
                leg = _map_feed_leg(str(raw_leg), topology)
                breaker_id = (
                    str(mapped_info["breaker_id"])
                    if mapped_info
                    else breakers_json[(idx - 1) % len(breakers_json)]["id"]
                )
            elif mapped_info:
                leg = _map_feed_leg(str(mapped_info["leg"]), topology)
                breaker_id = str(mapped_info["breaker_id"])
            else:
                br = breakers_json[(idx - 1) % len(breakers_json)]
                leg = str(br["leg"])
                breaker_id = str(br["id"])

            socket_type = (
                str(mapped_info["socket_type"])
                if mapped_info and not getattr(outlet, "type", None)
                else _extract_socket_type(outlet)
            )
            outlets_json.append(
                {
                    "name": outlet.name,
                    "leg": leg,
                    "breaker_id": breaker_id,
                    "socket_type": socket_type,
                }
            )
            pdu_outlet_lookup[(pdu_dev.pk, outlet.name)] = (leg, breaker_id)

        if up["upstream_type"] == "virtual" or up["upstream_id"] is None:
            unmodeled_nodes.append(
                {
                    "id": f"pdu-{pdu_dev.pk}",
                    "name": pdu_dev.name,
                    "kind": "pdu",
                    "reason": "Orphaned PDU has no upstream PowerFeed or parent PDU cable.",
                    "remediation_hint": "Cable PDU PowerPort to a PowerFeed or attach a virtual feed in the UI sandbox.",
                }
            )

        pdus_json.append(
            {
                "id": f"pdu-{pdu_dev.pk}",
                "name": pdu_dev.name,
                "upstream_type": up["upstream_type"],
                "upstream_id": up["upstream_id"],
                "upstream_outlet_name": up["upstream_outlet_name"],
                "upstream_breaker_id": None,
                "vendor_profile": profile["id"] if profile else None,
                "breaker_tech": breaker_tech,
                "neutral_rating_a": neutral_amps,
                "rated_amps": rated_amps,
                "status": _normalize_status(getattr(pdu_dev, "status", "active")),
                "breakers": breakers_json,
                "outlets": outlets_json,
            }
        )
        if include_telemetry:
            sample = extract_pdu_telemetry(
                pdu_dev,
                adapter.get_device_config_context(pdu_dev),
                vendor_name=str(vendor_name or ""),
            )
            if sample is not None:
                telemetry_json.append(sample)

    # Resolve parent breaker IDs for cascaded PDUs after all outlets are indexed
    for pdu_entry in pdus_json:
        if (
            pdu_entry["upstream_type"] == "pdu"
            and pdu_entry["upstream_id"]
            and pdu_entry["upstream_outlet_name"]
        ):
            parent_pk_str = str(pdu_entry["upstream_id"]).removeprefix("pdu-")
            for (pk_key, out_name), (_, br_id) in pdu_outlet_lookup.items():
                if str(pk_key) == parent_pk_str and out_name == pdu_entry["upstream_outlet_name"]:
                    pdu_entry["upstream_breaker_id"] = br_id
                    break

    # 6. Serialize Server / Compute / Network Devices
    devices_json: list[dict[str, Any]] = []
    for dev in sorted(server_objs, key=lambda d: str(d.pk)):
        ports = device_ports_cache.get(dev.pk, [])
        ctx = adapter.get_device_config_context(dev)
        wyesim_ctx = ctx.get("wyesim", {}) if isinstance(ctx, dict) else {}
        cf = _custom_fields(dev)
        modules = adapter.get_modules_for_device(dev, user)
        module_extra_w = _aggregate_module_draw(dev, modules, warnings) if modules else 0.0

        psus_json: list[dict[str, Any]] = []
        plug_type: str | None = None
        fallback_used = False

        for port in ports:
            matched_pdu, matched_outlet = server_psu_links.get((dev.pk, port.pk), (None, None))
            if matched_pdu is None or matched_outlet is None:
                continue
            p_plug = _extract_plug_type(port)
            if p_plug and p_plug in _ALLOWED_PLUGS and plug_type is None:
                plug_type = p_plug
            leg, br_id = pdu_outlet_lookup.get((matched_pdu.pk, matched_outlet.name), ("L1", None))
            draw_w, draw_source = _resolve_port_draw(
                port, dev, ctx, fallback_watts, max(1, len(ports))
            )
            if draw_source == "fallback_assumption":
                fallback_used = True
            pf_raw = (
                wyesim_ctx.get("power_factor", cf.get("wyesim_power_factor", default_pf))
                if isinstance(wyesim_ctx, dict)
                else default_pf
            )
            thd_raw = (
                wyesim_ctx.get("third_harmonic_ratio", default_thd)
                if isinstance(wyesim_ctx, dict)
                else default_thd
            )
            psus_json.append(
                {
                    "port_id": str(getattr(port, "name", f"pp-{port.pk}")),
                    "pdu_id": f"pdu-{matched_pdu.pk}",
                    "outlet_name": matched_outlet.name,
                    "leg": leg,
                    "breaker_id": br_id,
                    "draw_w": draw_w,
                    "power_factor": max(0.5, min(1.0, float(pf_raw))),
                    "third_harmonic_ratio": max(0.0, min(0.6, float(thd_raw))),
                    "draw_source": draw_source,
                }
            )

        if not psus_json:
            unmodeled_nodes.append(
                {
                    "id": f"dev-{dev.pk}",
                    "name": dev.name,
                    "kind": "device",
                    "reason": "Device has no cabled PowerPort connected to an accessible PowerOutlet.",
                    "remediation_hint": "Cable server PowerPorts to PDU PowerOutlets in NetBox.",
                }
            )
            continue

        if module_extra_w > 0:
            share = module_extra_w / len(psus_json)
            for psu in psus_json:
                psu["draw_w"] += share

        if fallback_used:
            _add_warning_once(
                warnings,
                warn_seen,
                "fallback_draw_assumption",
                "warning",
                (
                    f"Device {dev.name} is missing draw metadata; applied "
                    f"default_fallback_watts={fallback_watts:.0f}W assumption."
                ),
                f"dev-{dev.pk}",
            )

        failover_behavior = str(
            (wyesim_ctx.get("failover_behavior") if isinstance(wyesim_ctx, dict) else None)
            or cf.get("wyesim_failover_behavior")
            or "seamless"
        )
        if failover_behavior not in {
            "seamless",
            "cold-redundancy",
            "hard-shutdown",
            "gpu-power-brake",
        }:
            failover_behavior = "seamless"
        min_psus = int(
            (wyesim_ctx.get("min_psus_required") if isinstance(wyesim_ctx, dict) else None)
            or cf.get("wyesim_min_psus_required")
            or 1
        )
        load_factor = float(
            (wyesim_ctx.get("failover_load_factor") if isinstance(wyesim_ctx, dict) else None)
            or cf.get("wyesim_failover_load_factor")
            or 1.0
        )

        dt = getattr(dev, "device_type", None)
        raw_pos = getattr(dev, "position", None)
        u_position = int(raw_pos) if raw_pos is not None else None
        raw_u_h = getattr(dt, "u_height", 1) if dt is not None else 1
        u_height = int(raw_u_h) if raw_u_h is not None else 1

        devices_json.append(
            {
                "id": f"dev-{dev.pk}",
                "name": dev.name,
                "status": _normalize_status(getattr(dev, "status", "active")),
                "u_position": u_position,
                "u_height": max(0, min(42, u_height)),
                "failover_behavior": failover_behavior,
                "min_psus_required": max(1, min_psus),
                "failover_load_factor": max(0.0, min(1.0, load_factor)),
                "plug_type": plug_type,
                "psus": psus_json,
            }
        )

    return {
        "schema_version": "1.0",
        "source": {
            "platform": "netbox",
            "version": adapter.get_netbox_version(),
            "rack_id": rack.pk,
            "rack_name": rack.name,
            "include_planned": bool(include_planned),
        },
        "compliance_profile": compliance_profile,
        "ambient_temp_c": ambient_temp_c,
        "cable_derating_factor": 1.0,
        "feeds": feeds_json,
        "pdus": pdus_json,
        "devices": devices_json,
        "unmodeled_nodes": unmodeled_nodes,
        "warnings": warnings,
        "advisories": advisories,
        "telemetry": telemetry_json,
        "orv3_busbars": [],
        "cooling_cdus": [],
    }


def _paginate_racks_keyset(
    racks: list[Any],
    cursor: int | None,
    limit: int,
) -> tuple[list[Any], int, int | None, bool]:
    """Keyset cursor pagination (ORDER BY pk ASC, pk > cursor) for hyperscale panels/sites."""
    safe_limit = max(1, min(500, int(limit)))
    ordered = sorted(racks, key=lambda r: int(r.pk))
    total = len(ordered)
    if cursor is not None:
        ordered = [r for r in ordered if int(r.pk) > int(cursor)]
    page = ordered[:safe_limit]
    has_more = len(ordered) > safe_limit
    next_cursor = int(page[-1].pk) if has_more and page else None
    return page, total, next_cursor, has_more


def extract_power_panel_rollup(
    power_panel: Any,
    user: Any,
    *,
    include_planned: bool = True,
    include_telemetry: bool = True,
    cursor: int | None = None,
    limit: int = 50,
    plugin_settings: dict[str, Any] | None = None,
    orm: NetBoxOrmAdapter | None = None,
) -> dict[str, Any]:
    """Extract RBAC-restricted rack topologies fed by a PowerPanel with cursor pagination."""
    adapter: NetBoxOrmAdapter = orm if orm is not None else LiveNetBoxOrmAdapter()
    racks = adapter.get_power_panel_racks(power_panel, user)
    page, total_racks, next_cursor, has_more = _paginate_racks_keyset(racks, cursor, limit)
    rack_payloads = [
        extract_rack_topology(
            rack,
            user,
            include_planned=include_planned,
            include_telemetry=include_telemetry,
            plugin_settings=plugin_settings,
            orm=adapter,
        )
        for rack in page
    ]
    return {
        "scope": "power_panel",
        "scope_id": power_panel.pk,
        "scope_name": power_panel.name,
        "include_planned": bool(include_planned),
        "racks": rack_payloads,
        "total_racks": total_racks,
        "next_cursor": next_cursor,
        "has_more": has_more,
        "warnings": [],
    }


def extract_site_rollup(
    site: Any,
    user: Any,
    *,
    include_planned: bool = True,
    include_telemetry: bool = True,
    cursor: int | None = None,
    limit: int = 50,
    plugin_settings: dict[str, Any] | None = None,
    orm: NetBoxOrmAdapter | None = None,
) -> dict[str, Any]:
    """Extract RBAC-restricted rack topologies belonging to a Site with cursor pagination."""
    adapter: NetBoxOrmAdapter = orm if orm is not None else LiveNetBoxOrmAdapter()
    racks = adapter.get_site_racks(site, user)
    page, total_racks, next_cursor, has_more = _paginate_racks_keyset(racks, cursor, limit)
    rack_payloads = [
        extract_rack_topology(
            rack,
            user,
            include_planned=include_planned,
            include_telemetry=include_telemetry,
            plugin_settings=plugin_settings,
            orm=adapter,
        )
        for rack in page
    ]
    return {
        "scope": "site",
        "scope_id": site.pk,
        "scope_name": site.name,
        "include_planned": bool(include_planned),
        "racks": rack_payloads,
        "total_racks": total_racks,
        "next_cursor": next_cursor,
        "has_more": has_more,
        "warnings": [],
    }
