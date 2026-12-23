from __future__ import annotations

from unittest.mock import patch

from netbox_wyesim.api.views import (
    PowerPanelTopologyAPIView,
    SiteTopologyAPIView,
    _parse_limit,
    _resolve_api_branch,
)
from netbox_wyesim.services.telemetry_ingestor import (
    extract_pdu_telemetry,
    normalize_vendor_telemetry,
)
from netbox_wyesim.services.topology_extractor import (
    _extract_plug_type,
    extract_power_panel_rollup,
    extract_rack_topology,
    extract_site_rollup,
)

from .conftest import (
    FakeDevice,
    FakeDeviceType,
    FakeManufacturer,
    FakeNetBoxOrmAdapter,
    FakePowerFeed,
    FakePowerOutlet,
    FakePowerPanel,
    FakePowerPort,
    FakeRack,
    FakeRole,
    FakeSite,
    FakeUser,
)


def test_vendor_telemetry_quirk_normalization():
    vertiv = normalize_vendor_telemetry(
        "Vertiv Liebert",
        {"voltage_16bit": 4150, "l1_a": 12.4, "l2_a": 11.8, "l3_a": 12.1},
    )
    assert vertiv["voltage_v"] == 415.0
    assert vertiv["phase_amps"] == {"L1": 12.4, "L2": 11.8, "L3": 12.1}
    assert "vertiv_16bit_voltage_decode" in vertiv["quirks_applied"]

    vertiv_wrap = normalize_vendor_telemetry(
        "Vertiv",
        {"voltage_int": 159, "voltage_frac": 2, "high_range_flag": True},
    )
    assert vertiv_wrap["voltage_v"] == 415.2
    assert "vertiv_int_frac_voltage_decode" in vertiv_wrap["quirks_applied"]

    legrand = normalize_vendor_telemetry(
        "Legrand",
        {"present_status": 0.01, "unit_exponent": -2, "L1": 9.5},
    )
    assert legrand["present_status_online"] is True
    assert legrand["phase_amps"] == {"L1": 9.5}
    assert "legrand_unit_exponent_minus2_fix" in legrand["quirks_applied"]


def test_rack_extractor_includes_or_excludes_diode_telemetry():
    site = FakeSite(pk=1, name="DC1")
    rack = FakeRack(pk=10, name="R10", site=site)
    panel = FakePowerPanel(pk=1, name="Panel-A")
    feed = FakePowerFeed(
        pk=1, name="Feed-A", power_panel=panel, rack=rack, voltage=415, amperage=60
    )
    pdu_dt = FakeDeviceType(
        slug="legrand-pxg-3p32a",
        model="PXG",
        manufacturer=FakeManufacturer("Legrand"),
        u_height=0,
    )
    pdu = FakeDevice(
        pk=20,
        name="PDU-A",
        rack=rack,
        device_type=pdu_dt,
        role=FakeRole(slug="pdu", name="PDU"),
        custom_field_data={
            "wyesim_diode_telemetry": {
                "source": "diode",
                "captured_at": "2026-12-23T12:00:00Z",
                "vendor": "Legrand",
                "present_status": 0.01,
                "unit_exponent": -2,
                "phase_amps": {"L1": 14.2, "L2": 10.1, "L3": 9.8},
                "total_active_w": 7800,
            }
        },
    )
    inlet = FakePowerPort(pk=100, name="In-A", device=pdu, connected_endpoints=[feed])
    out = FakePowerOutlet(pk=200, name="Outlet 1", device=pdu, power_port=inlet)

    sample = extract_pdu_telemetry(pdu, {}, vendor_name="Legrand")
    assert sample is not None
    assert sample["pdu_id"] == "pdu-20"
    assert sample["source"] == "diode"
    assert sample["phase_amps"]["L1"] == 14.2

    orm = FakeNetBoxOrmAdapter(devices=[pdu], feeds=[feed], ports=[inlet], outlets=[out])
    with_tel = extract_rack_topology(rack, FakeUser(), include_telemetry=True, orm=orm)
    assert len(with_tel["telemetry"]) == 1
    assert with_tel["telemetry"][0]["total_active_w"] == 7800.0
    assert with_tel["orv3_busbars"] == []
    assert with_tel["cooling_cdus"] == []

    without_tel = extract_rack_topology(rack, FakeUser(), include_telemetry=False, orm=orm)
    assert without_tel["telemetry"] == []


def test_rollup_keyset_cursor_pagination_and_rbac():
    site = FakeSite(pk=1, name="Hyperscale-1")
    panel = FakePowerPanel(pk=1, name="Panel-A")
    racks = [FakeRack(pk=pk, name=f"R{pk:02d}", site=site) for pk in (1, 2, 3, 4, 5)]
    feeds = [
        FakePowerFeed(
            pk=pk,
            name=f"Feed-{pk}",
            power_panel=panel,
            rack=r,
            voltage=415,
            amperage=60,
        )
        for pk, r in enumerate(racks, start=1)
    ]

    orm = FakeNetBoxOrmAdapter(devices=[], feeds=feeds, ports=[], outlets=[])

    # First page (limit=2)
    p1 = extract_site_rollup(site, FakeUser(), limit=2, orm=orm)
    assert p1["total_racks"] == 5
    assert [r["source"]["rack_id"] for r in p1["racks"]] == [1, 2]
    assert p1["has_more"] is True
    assert p1["next_cursor"] == 2

    # Second page (cursor=2, limit=2)
    p2 = extract_site_rollup(site, FakeUser(), cursor=p1["next_cursor"], limit=2, orm=orm)
    assert [r["source"]["rack_id"] for r in p2["racks"]] == [3, 4]
    assert p2["has_more"] is True
    assert p2["next_cursor"] == 4

    # Final page (cursor=4, limit=2)
    p3 = extract_power_panel_rollup(panel, FakeUser(), cursor=p2["next_cursor"], limit=2, orm=orm)
    assert [r["source"]["rack_id"] for r in p3["racks"]] == [5]
    assert p3["has_more"] is False
    assert p3["next_cursor"] is None

    # RBAC-restricted user cannot see feed 3 (rack 3)
    restricted = FakeUser(hidden_feed_pks={3})
    pr = extract_site_rollup(site, restricted, limit=10, orm=orm)
    assert pr["total_racks"] == 4
    assert [r["source"]["rack_id"] for r in pr["racks"]] == [1, 2, 4, 5]


def test_extract_plug_type_maps_netbox_inlet_types():
    class _Port:
        def __init__(self, port_type: str):
            self.type = port_type

    assert _extract_plug_type(_Port("iec-60320-c14")) == "C13"
    assert _extract_plug_type(_Port("iec-60320-c16")) == "C15"
    assert _extract_plug_type(_Port("iec-60320-c20")) == "C19"
    assert _extract_plug_type(_Port("iec-60320-c22")) == "C21"
    assert _extract_plug_type(_Port("iec-60320-c13")) == "C13"
    assert _extract_plug_type(_Port("iec-60320-c19")) == "C19"
    assert _extract_plug_type(_Port("nema-l6-30p")) is None


def test_limit_clamping_and_branch_header_propagation():
    assert _parse_limit(None) == 50
    assert _parse_limit("abc") == 50
    assert _parse_limit("-5") == 1
    assert _parse_limit("0") == 1
    assert _parse_limit("25") == 25
    assert _parse_limit("999999") == 200

    class _PermUser:
        is_authenticated = True

        def has_perm(self, perm: str) -> bool:
            return True

    class _Obj:
        pk = 1
        name = "Panel-1"

    class _Req:
        def __init__(self, limit_val: str, branch: str = ""):
            self.user = _PermUser()
            self.query_params = {"limit": limit_val}
            self.headers = {"X-NetBox-Branch": branch} if branch else {}
            self.META = {"HTTP_X_NETBOX_BRANCH": branch} if branch else {}

    assert _resolve_api_branch(_Req("10", "feat-branch")) == "feat-branch"

    class _FakeManager:
        def restrict(self, user, action):
            return self

        def filter(self, **kwargs):
            return self

        def first(self):
            return _Obj()

    captured_limits: list[int] = []

    def _fake_panel_rollup(*args, **kwargs):
        captured_limits.append(kwargs["limit"])
        return {
            "scope": "power_panel",
            "scope_id": 1,
            "scope_name": "Panel-1",
            "include_planned": True,
            "racks": [{"source": {"rack_id": 1, "rack_name": "R1"}}],
            "total_racks": 1,
            "next_cursor": None,
            "has_more": False,
            "warnings": [],
        }

    def _fake_site_rollup(*args, **kwargs):
        captured_limits.append(kwargs["limit"])
        return {
            "scope": "site",
            "scope_id": 1,
            "scope_name": "Site-1",
            "include_planned": True,
            "racks": [{"source": {"rack_id": 1, "rack_name": "R1"}}],
            "total_racks": 1,
            "next_cursor": None,
            "has_more": False,
            "warnings": [],
        }

    import dcim.models as dcim_models

    with (
        patch.object(dcim_models.PowerPanel, "objects", _FakeManager(), create=True),
        patch.object(dcim_models.Site, "objects", _FakeManager(), create=True),
        patch("netbox_wyesim.api.views.extract_power_panel_rollup", side_effect=_fake_panel_rollup),
        patch("netbox_wyesim.api.views.extract_site_rollup", side_effect=_fake_site_rollup),
    ):
        resp_neg = PowerPanelTopologyAPIView().get(_Req("-5", "br-neg"), pk=1)
        resp_big = SiteTopologyAPIView().get(_Req("999999", "br-big"), pk=1)

    assert captured_limits == [1, 200]
    assert resp_neg.data["racks"][0]["source"]["branch"] == "br-neg"
    assert resp_big.data["racks"][0]["source"]["branch"] == "br-big"
