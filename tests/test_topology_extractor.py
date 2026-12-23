from netbox_wyesim.services.topology_extractor import (
    extract_power_panel_rollup,
    extract_rack_topology,
    extract_site_rollup,
)

from .conftest import (
    FakeDevice,
    FakeDeviceType,
    FakeManufacturer,
    FakeModule,
    FakeModuleType,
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


def _common_types():
    pdu_mfr = FakeManufacturer("APC")
    srv_mfr = FakeManufacturer("Dell")
    return (
        FakeDeviceType(
            slug="apc-apdu11450me", model="APDU11450ME", manufacturer=pdu_mfr, u_height=0
        ),
        FakeDeviceType(slug="r760xa", model="PowerEdge R760xa", manufacturer=srv_mfr, u_height=2),
        FakeRole(slug="pdu", name="PDU"),
        FakeRole(slug="server", name="Server"),
    )


def test_0u_pdu_adjacent_rack_pdu_direct_feed_union_and_fallback_chain():
    pdu_dt, srv_dt, pdu_role, srv_role = _common_types()
    site = FakeSite(pk=1, name="DC1")
    rack_target = FakeRack(pk=10, name="R10", site=site)
    rack_adj = FakeRack(pk=11, name="R11", site=site)
    panel_a = FakePowerPanel(pk=1, name="Panel-A")
    panel_b = FakePowerPanel(pk=2, name="Panel-B")
    feed_direct = FakePowerFeed(
        pk=100, name="Feed-A", power_panel=panel_a, rack=rack_target, voltage=415, amperage=60
    )
    feed_cabled = FakePowerFeed(
        pk=101, name="Feed-B", power_panel=panel_b, rack=None, voltage=415, amperage=60
    )

    # 0U PDU (position=None) + adjacent-rack PDU
    pdu_a = FakeDevice(
        pk=200, name="PDU-A-0U", rack=rack_target, device_type=pdu_dt, role=pdu_role, position=None
    )
    pdu_b = FakeDevice(
        pk=201, name="PDU-B-ADJ", rack=rack_adj, device_type=pdu_dt, role=pdu_role, position=None
    )
    inlet_a = FakePowerPort(pk=300, name="Inlet-A", device=pdu_a, connected_endpoints=[feed_direct])
    inlet_b = FakePowerPort(pk=301, name="Inlet-B", device=pdu_b, connected_endpoints=[feed_cabled])
    # Deliberately leave power_port=None to exercise single-inlet fallback warning
    out_a1 = FakePowerOutlet(pk=400, name="Outlet 1", device=pdu_a, power_port=None, feed_leg=None)
    out_b1 = FakePowerOutlet(
        pk=401, name="Outlet 1", device=pdu_b, power_port=inlet_b, feed_leg="B"
    )

    # Active server testing allocated_draw vs fallback_assumption + modular line card rollup
    srv_alloc = FakeDevice(
        pk=500, name="srv-alloc", rack=rack_target, device_type=srv_dt, role=srv_role, position=10
    )
    ps_alloc_a = FakePowerPort(
        pk=600, name="PS1", device=srv_alloc, allocated_draw=1000, connected_endpoints=[out_a1]
    )
    ps_alloc_b = FakePowerPort(
        pk=601, name="PS2", device=srv_alloc, maximum_draw=1400, connected_endpoints=[out_b1]
    )
    mod_with_draw = FakeModule(
        pk=700, device=srv_alloc, module_type=FakeModuleType({"wyesim_draw_w": 200})
    )
    mod_unknown = FakeModule(pk=701, device=srv_alloc, module_type=FakeModuleType({}))

    # Fallback-watts server + uncabled server + planned server + offline server
    srv_fb = FakeDevice(
        pk=501,
        name="srv-fallback",
        rack=rack_target,
        device_type=srv_dt,
        role=srv_role,
        position=14,
        config_context={"wyesim": {"draw_w": 900}},
    )
    ps_fb = FakePowerPort(pk=602, name="PS1", device=srv_fb, connected_endpoints=[out_a1])
    srv_raw = FakeDevice(
        pk=502,
        name="srv-raw-fallback",
        rack=rack_target,
        device_type=srv_dt,
        role=srv_role,
        position=16,
    )
    ps_raw = FakePowerPort(pk=603, name="PS1", device=srv_raw, connected_endpoints=[out_b1])
    srv_uncabled = FakeDevice(
        pk=503,
        name="srv-uncabled",
        rack=rack_target,
        device_type=srv_dt,
        role=srv_role,
        position=20,
    )
    srv_planned = FakeDevice(
        pk=504,
        name="srv-planned",
        rack=rack_target,
        device_type=srv_dt,
        role=srv_role,
        position=24,
        status="planned",
    )
    ps_planned = FakePowerPort(
        pk=604, name="PS1", device=srv_planned, allocated_draw=500, connected_endpoints=[out_a1]
    )
    srv_offline = FakeDevice(
        pk=505,
        name="srv-offline",
        rack=rack_target,
        device_type=srv_dt,
        role=srv_role,
        position=28,
        status="offline",
    )

    orm = FakeNetBoxOrmAdapter(
        devices=[pdu_a, pdu_b, srv_alloc, srv_fb, srv_raw, srv_uncabled, srv_planned, srv_offline],
        feeds=[feed_direct, feed_cabled],
        ports=[inlet_a, inlet_b, ps_alloc_a, ps_alloc_b, ps_fb, ps_raw, ps_planned],
        outlets=[out_a1, out_b1],
        modules=[mod_with_draw, mod_unknown],
    )

    payload = extract_rack_topology(rack_target, FakeUser(), include_planned=True, orm=orm)
    assert payload["schema_version"] == "1.0"
    assert {f["id"] for f in payload["feeds"]} == {"feed-100", "feed-101"}
    assert {p["id"] for p in payload["pdus"]} == {"pdu-200", "pdu-201"}
    dev_map = {d["name"]: d for d in payload["devices"]}
    assert "srv-offline" not in dev_map
    assert "srv-planned" in dev_map
    assert "srv-uncabled" in {u["name"] for u in payload["unmodeled_nodes"]}

    # Draw fallback chain & module rollup (+100W per PSU on srv-alloc)
    ps_map = {p["port_id"]: p for p in dev_map["srv-alloc"]["psus"]}
    assert ps_map["PS1"]["draw_source"] == "allocated_draw" and ps_map["PS1"]["draw_w"] == 1100.0
    assert ps_map["PS2"]["draw_source"] == "maximum_draw" and ps_map["PS2"]["draw_w"] == 1500.0
    assert dev_map["srv-fallback"]["psus"][0]["draw_source"] == "config_context"
    assert dev_map["srv-raw-fallback"]["psus"][0]["draw_source"] == "fallback_assumption"
    assert dev_map["srv-raw-fallback"]["psus"][0]["draw_w"] == 300.0

    warn_codes = {w["code"] for w in payload["warnings"]}
    assert {
        "unmapped_internal_power_port",
        "modular_linecard_unmodeled",
        "fallback_draw_assumption",
    } <= warn_codes

    # include_planned=False excludes planned device cleanly
    active_only = extract_rack_topology(rack_target, FakeUser(), include_planned=False, orm=orm)
    assert "srv-planned" not in {d["name"] for d in active_only["devices"]}


def test_cascaded_pdus_depth_3_and_cycle_guard():
    pdu_dt, srv_dt, pdu_role, srv_role = _common_types()
    rack = FakeRack(pk=1, name="R-CAS")
    feed = FakePowerFeed(pk=1, name="Feed-A", rack=rack, voltage=400, amperage=63)
    p1 = FakeDevice(
        pk=10, name="PDU-1", rack=rack, device_type=pdu_dt, role=pdu_role, position=None
    )
    p2 = FakeDevice(
        pk=11, name="PDU-2", rack=rack, device_type=pdu_dt, role=pdu_role, position=None
    )
    p3 = FakeDevice(
        pk=12, name="PDU-3", rack=rack, device_type=pdu_dt, role=pdu_role, position=None
    )
    in1 = FakePowerPort(pk=100, name="In1", device=p1, connected_endpoints=[feed])
    out1 = FakePowerOutlet(pk=200, name="Outlet 1", device=p1, power_port=in1, feed_leg="A")
    in2 = FakePowerPort(pk=101, name="In2", device=p2, connected_endpoints=[out1])
    out2 = FakePowerOutlet(pk=201, name="Outlet 7", device=p2, power_port=in2, feed_leg="B")
    in3 = FakePowerPort(pk=102, name="In3", device=p3, connected_endpoints=[out2])
    out3 = FakePowerOutlet(pk=202, name="Outlet 3", device=p3, power_port=in3, feed_leg="C")
    srv = FakeDevice(
        pk=20, name="srv-leaf", rack=rack, device_type=srv_dt, role=srv_role, position=1
    )
    srv_ps = FakePowerPort(
        pk=103, name="PS1", device=srv, allocated_draw=1200, connected_endpoints=[out3]
    )

    orm = FakeNetBoxOrmAdapter(
        devices=[p1, p2, p3, srv],
        feeds=[feed],
        ports=[in1, in2, in3, srv_ps],
        outlets=[out1, out2, out3],
    )
    payload = extract_rack_topology(rack, FakeUser(), orm=orm)
    pmap = {p["name"]: p for p in payload["pdus"]}
    assert pmap["PDU-1"]["upstream_type"] == "feed"
    assert pmap["PDU-2"]["upstream_type"] == "pdu" and pmap["PDU-2"]["upstream_id"] == "pdu-10"
    assert pmap["PDU-3"]["upstream_type"] == "pdu" and pmap["PDU-3"]["upstream_id"] == "pdu-11"
    assert pmap["PDU-2"]["upstream_breaker_id"] == "B1"

    # Self-loop cycle safety
    in_self = FakePowerPort(pk=199, name="InSelf", device=p1, connected_endpoints=[out1])
    orm_cycle = FakeNetBoxOrmAdapter(devices=[p1], feeds=[], ports=[in_self], outlets=[out1])
    cyc = extract_rack_topology(rack, FakeUser(), orm=orm_cycle)
    assert any(w["code"] == "pdu_cascade_cycle" for w in cyc["warnings"])


def test_delta_leg_mapping_and_negative_dc_voltage():
    pdu_dt, srv_dt, pdu_role, srv_role = _common_types()
    rack = FakeRack(pk=2, name="R-DELTA-DC")
    delta_feed = FakePowerFeed(
        pk=10,
        name="Feed-Delta",
        rack=rack,
        voltage=208,
        amperage=60,
        supply="ac",
        phase="three-phase",
    )
    dc_feed = FakePowerFeed(
        pk=11,
        name="Feed-DC",
        rack=rack,
        voltage=-48,
        amperage=200,
        supply="dc",
        phase="single-phase",
    )

    pdu_d = FakeDevice(
        pk=30, name="PDU-Delta", rack=rack, device_type=pdu_dt, role=pdu_role, position=None
    )
    in_d = FakePowerPort(pk=300, name="In", device=pdu_d, connected_endpoints=[delta_feed])
    out_d = FakePowerOutlet(pk=301, name="Outlet 2", device=pdu_d, power_port=in_d, feed_leg="B")

    pdu_dc = FakeDevice(
        pk=31, name="PDU-DC", rack=rack, device_type=pdu_dt, role=pdu_role, position=None
    )
    in_dc = FakePowerPort(pk=302, name="InDC", device=pdu_dc, connected_endpoints=[dc_feed])
    out_dc = FakePowerOutlet(pk=303, name="Outlet 1", device=pdu_dc, power_port=in_dc)

    orm = FakeNetBoxOrmAdapter(
        devices=[pdu_d, pdu_dc],
        feeds=[delta_feed, dc_feed],
        ports=[in_d, in_dc],
        outlets=[out_d, out_dc],
    )
    payload = extract_rack_topology(rack, FakeUser(), orm=orm)
    fmap = {f["name"]: f for f in payload["feeds"]}
    assert fmap["Feed-Delta"]["topology"] == "3P_DELTA"
    assert fmap["Feed-Delta"]["topology_source"] == "inferred"
    assert fmap["Feed-DC"]["supply"] == "DC" and fmap["Feed-DC"]["voltage_v"] == 48.0
    pmap = {p["name"]: p for p in payload["pdus"]}
    assert pmap["PDU-Delta"]["outlets"][0]["leg"] == "L23"
    assert pmap["PDU-DC"]["outlets"][0]["leg"] == "DC"


def test_rbac_redacts_hidden_feed_and_device_without_leaking_or_crashing():
    pdu_dt, srv_dt, pdu_role, srv_role = _common_types()
    rack = FakeRack(pk=3, name="R-RBAC")
    secret_feed = FakePowerFeed(
        pk=900, name="TOP-SECRET-PANEL-FEED", rack=rack, voltage=415, amperage=60
    )
    secret_pdu = FakeDevice(
        pk=901, name="SECRET-PDU", rack=rack, device_type=pdu_dt, role=pdu_role, position=None
    )
    inlet_s = FakePowerPort(pk=910, name="In", device=secret_pdu, connected_endpoints=[secret_feed])
    out_s = FakePowerOutlet(
        pk=920, name="Outlet 1", device=secret_pdu, power_port=inlet_s, feed_leg="A"
    )
    visible_srv = FakeDevice(
        pk=902, name="public-srv", rack=rack, device_type=srv_dt, role=srv_role, position=5
    )
    ps = FakePowerPort(
        pk=911, name="PS1", device=visible_srv, allocated_draw=800, connected_endpoints=[out_s]
    )

    orm = FakeNetBoxOrmAdapter(
        devices=[secret_pdu, visible_srv],
        feeds=[secret_feed],
        ports=[inlet_s, ps],
        outlets=[out_s],
    )
    restricted_user = FakeUser(username="tenant-a", hidden_device_pks={901}, hidden_feed_pks={900})
    payload = extract_rack_topology(rack, restricted_user, orm=orm)

    raw_text = str(payload)
    assert "TOP-SECRET-PANEL-FEED" not in raw_text
    assert "SECRET-PDU" not in raw_text
    assert payload["feeds"] == []
    assert any(w["code"] == "permission_redacted" for w in payload["warnings"])


def test_power_panel_and_site_rollup_extraction():
    pdu_dt, srv_dt, pdu_role, srv_role = _common_types()
    site = FakeSite(pk=5, name="HQ-DC")
    panel = FakePowerPanel(pk=7, name="Panel-Main")
    r1 = FakeRack(pk=1, name="R01", site=site)
    r2 = FakeRack(pk=2, name="R02", site=site)
    f1 = FakePowerFeed(pk=1, name="F1", power_panel=panel, rack=r1, voltage=415, amperage=60)
    f2 = FakePowerFeed(pk=2, name="F2", power_panel=panel, rack=r2, voltage=415, amperage=60)
    pdu1 = FakeDevice(
        pk=10, name="PDU-1", rack=r1, device_type=pdu_dt, role=pdu_role, position=None
    )
    in1 = FakePowerPort(pk=100, name="In1", device=pdu1, connected_endpoints=[f1])
    out1 = FakePowerOutlet(pk=200, name="Outlet 1", device=pdu1, power_port=in1)
    srv1 = FakeDevice(pk=20, name="srv-1", rack=r1, device_type=srv_dt, role=srv_role, position=1)
    ps1 = FakePowerPort(
        pk=101, name="PS1", device=srv1, allocated_draw=900, connected_endpoints=[out1]
    )
    orm = FakeNetBoxOrmAdapter(
        devices=[pdu1, srv1], feeds=[f1, f2], ports=[in1, ps1], outlets=[out1]
    )

    panel_roll = extract_power_panel_rollup(panel, FakeUser(), orm=orm)
    assert panel_roll["scope"] == "power_panel"
    assert len(panel_roll["racks"]) == 2

    site_roll = extract_site_rollup(site, FakeUser(), orm=orm)
    assert site_roll["scope"] == "site"
    assert {r["source"]["rack_name"] for r in site_roll["racks"]} == {"R01", "R02"}

    # Restricted user hides feed 2 -> panel rollup omits R02 cleanly
    panel_restricted = extract_power_panel_rollup(panel, FakeUser(hidden_feed_pks={2}), orm=orm)
    assert {r["source"]["rack_name"] for r in panel_restricted["racks"]} == {"R01"}
