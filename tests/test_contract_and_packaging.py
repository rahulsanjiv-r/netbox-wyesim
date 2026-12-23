import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from netbox_wyesim.services.topology_extractor import extract_rack_topology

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

PLUGIN_ROOT = Path(__file__).resolve().parent.parent


def _resolve_wyesim_root() -> Path | None:
    """Locate sibling/configured wyesim checkout for cross-language tests."""
    env_dir = os.environ.get("WYESIM_DIR")
    candidates: list[Path] = []
    if env_dir:
        candidates.append(Path(env_dir))
    else:
        candidates.extend(
            [
                PLUGIN_ROOT.parent / "wyesim",
                PLUGIN_ROOT.parent.parent / "wyesim",
                Path.home() / "wyesim",
            ]
        )
    for cand in candidates:
        if (cand / "packages" / "core" / "src" / "index.ts").is_file():
            return cand
    return None


def test_static_bundle_security_and_css_isolation():
    js_path = PLUGIN_ROOT / "netbox_wyesim" / "static" / "netbox_wyesim" / "bundle.js"
    css_path = PLUGIN_ROOT / "netbox_wyesim" / "static" / "netbox_wyesim" / "bundle.css"
    assert js_path.exists() and js_path.stat().st_size > 1000
    assert css_path.exists() and css_path.stat().st_size > 500

    js_text = js_path.read_text(encoding="utf-8")
    for forbidden in ("eval(", "new Function"):
        assert forbidden not in js_text, f"Forbidden pattern in bundle.js: {forbidden}"

    # Verify our own UI source files never use raw DOM/HTML injection sinks when available
    wyesim_root = _resolve_wyesim_root()
    if wyesim_root is not None:
        ui_src = wyesim_root / "packages" / "netbox-ui" / "src"
        for src_file in sorted(ui_src.rglob("*.ts*")):
            src_text = src_file.read_text(encoding="utf-8")
            for sink in ("dangerouslySetInnerHTML", ".innerHTML", "eval(", "new Function", "style={{"):
                assert sink not in src_text, f"Forbidden sink {sink} in {src_file}"

    css_text = css_path.read_text(encoding="utf-8")
    # Every rule selector must be scoped under #wyesim-root (no bare html/body/:root)
    assert not re.search(r"(^|[},]\s*)(html|body|:root)\s*[{,]", css_text)
    assert "#wyesim-root" in css_text


def test_cross_language_contract_python_extractor_to_wyesim_core():
    site = FakeSite(pk=1, name="Demo")
    rack = FakeRack(pk=14, name="R14-AI", site=site)
    panel_a = FakePowerPanel(pk=1, name="Panel-A")
    panel_b = FakePowerPanel(pk=2, name="Panel-B")
    feed_a = FakePowerFeed(
        pk=1, name="Feed-A", power_panel=panel_a, rack=rack, voltage=415, amperage=60
    )
    feed_b = FakePowerFeed(
        pk=2, name="Feed-B", power_panel=panel_b, rack=rack, voltage=415, amperage=60
    )

    pdu_dt = FakeDeviceType(
        slug="apc-apdu11450me",
        model="APDU11450ME",
        manufacturer=FakeManufacturer("APC"),
        u_height=0,
    )
    srv_dt = FakeDeviceType(
        slug="r760xa", model="R760xa", manufacturer=FakeManufacturer("Dell"), u_height=2
    )
    pdu_role = FakeRole(slug="pdu", name="PDU")
    srv_role = FakeRole(slug="server", name="Server")

    pdu_a = FakeDevice(
        pk=10, name="PDU-A", rack=rack, device_type=pdu_dt, role=pdu_role, position=None
    )
    pdu_b = FakeDevice(
        pk=11, name="PDU-B", rack=rack, device_type=pdu_dt, role=pdu_role, position=None
    )
    in_a = FakePowerPort(pk=100, name="In-A", device=pdu_a, connected_endpoints=[feed_a])
    in_b = FakePowerPort(pk=101, name="In-B", device=pdu_b, connected_endpoints=[feed_b])

    # Create 12 outlets each (B1/B2/B3 populated by profile)
    outlets_a = [
        FakePowerOutlet(pk=200 + i, name=f"Outlet {i}", device=pdu_a, power_port=in_a)
        for i in range(1, 19)
    ]
    outlets_b = [
        FakePowerOutlet(pk=300 + i, name=f"Outlet {i}", device=pdu_b, power_port=in_b)
        for i in range(1, 19)
    ]

    # Pack all 3 servers onto B1 (Outlet 1, 2, 3 -> L1) so N-1 trips B1; auto-balancer must solve -> PASS
    devs = []
    ports = [in_a, in_b]
    for idx in range(3):
        d = FakeDevice(
            pk=400 + idx,
            name=f"gpu-{idx + 1}",
            rack=rack,
            device_type=srv_dt,
            role=srv_role,
            position=10 + idx * 2,
        )
        p1 = FakePowerPort(
            pk=500 + idx * 2,
            name="PS1",
            device=d,
            allocated_draw=1200,
            connected_endpoints=[outlets_a[idx]],
        )
        p2 = FakePowerPort(
            pk=501 + idx * 2,
            name="PS2",
            device=d,
            allocated_draw=1200,
            connected_endpoints=[outlets_b[idx]],
        )
        devs.append(d)
        ports.extend([p1, p2])

    orm = FakeNetBoxOrmAdapter(
        devices=[pdu_a, pdu_b, *devs],
        feeds=[feed_a, feed_b],
        ports=ports,
        outlets=[*outlets_a, *outlets_b],
    )
    extracted = extract_rack_topology(rack, FakeUser(), orm=orm)
    assert extracted["schema_version"] == "1.0"
    assert len(extracted["feeds"]) == 2
    assert len(extracted["pdus"]) == 2
    assert len(extracted["devices"]) == 3
    assert sum(len(d["psus"]) for d in extracted["devices"]) == 6

    wyesim_root = _resolve_wyesim_root()
    if wyesim_root is None or shutil.which("npx") is None:
        return

    script = (
        "import { IntermediateTopologySchema, evaluatePreChangeValidation, autoBalanceIntermediateTopology } "
        "from './packages/core/src/index.ts';"
        "let raw=''; process.stdin.on('data', c => raw += c);"
        "process.stdin.on('end', () => {"
        "  const t = IntermediateTopologySchema.parse(JSON.parse(raw));"
        "  const before = evaluatePreChangeValidation(t);"
        "  const bal = autoBalanceIntermediateTopology(t);"
        "  console.log(JSON.stringify({ before: before.overallVerdict, solved: bal.solved, after: bal.afterValidation.overallVerdict, moves: bal.moves.length }));"
        "});"
    )
    proc = subprocess.run(
        ["npx", "tsx", "-e", script],
        input=json.dumps(extracted),
        text=True,
        capture_output=True,
        cwd=str(wyesim_root),
        check=True,
    )
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    assert result["before"] == "FAIL"
    assert result["solved"] is True
    assert result["after"] == "PASS"
    assert result["moves"] >= 2
