"""Read-only Diode / Assurance PDU telemetry extractor with vendor quirk normalization.

Zero outbound network calls: reads telemetry snapshots stored by NetBox Diode,
Assurance, or operator sync scripts in PDU `config_context` or `custom_field_data`.
"""

from __future__ import annotations

from typing import Any


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if num == num and abs(num) != float("inf") else None


def normalize_vendor_telemetry(vendor: str, raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize known SNMP/API telemetry quirks (Vertiv 16-bit >255V, Legrand exponent -2)."""
    v_low = (vendor or "").strip().lower()
    quirks: list[str] = []
    phase_amps: dict[str, float] = {}

    voltage_v = _as_float(raw.get("voltage_v") or raw.get("input_voltage_v") or raw.get("voltage"))
    present_online: bool | None = (
        raw.get("present_status_online")
        if isinstance(raw.get("present_status_online"), bool)
        else None
    )

    if "vertiv" in v_low or "liebert" in v_low:
        raw_16 = _as_float(raw.get("voltage_16bit") or raw.get("raw_voltage_16bit"))
        v_int = _as_float(raw.get("voltage_int"))
        v_frac = _as_float(raw.get("voltage_frac"))
        if raw_16 is not None:
            voltage_v = raw_16 / 10.0 if raw_16 > 1000 else raw_16
            quirks.append("vertiv_16bit_voltage_decode")
        elif v_int is not None:
            adj_int = v_int + 256.0 if (0 <= v_int < 256 and raw.get("high_range_flag")) else v_int
            voltage_v = adj_int + ((v_frac or 0.0) / 10.0)
            quirks.append("vertiv_int_frac_voltage_decode")
        elif voltage_v is not None and voltage_v > 2550:
            voltage_v = voltage_v / 10.0
            quirks.append("vertiv_scaled_tenths_voltage")

    if "legrand" in v_low:
        exp = _as_float(raw.get("unit_exponent") or raw.get("present_status_exponent"))
        raw_status = _as_float(raw.get("present_status") or raw.get("present_status_raw"))
        if raw_status is not None and exp == -2:
            present_online = round(raw_status * 100) > 0
            quirks.append("legrand_unit_exponent_minus2_fix")
        elif raw_status is not None:
            present_online = raw_status > 0

    src_phases = raw.get("phase_amps") if isinstance(raw.get("phase_amps"), dict) else {}
    for canonical, aliases in (
        ("L1", ("L1", "l1_a", "phase_a_amps")),
        ("L2", ("L2", "l2_a", "phase_b_amps")),
        ("L3", ("L3", "l3_a", "phase_c_amps")),
        ("neutral", ("neutral", "neutral_a", "N")),
        ("DC", ("DC", "dc_a")),
    ):
        val = None
        for key in aliases:
            val = _as_float(src_phases.get(key) if key in src_phases else raw.get(key))
            if val is not None:
                break
        if val is not None and val >= 0:
            phase_amps[canonical] = val

    return {
        "voltage_v": voltage_v,
        "phase_amps": phase_amps,
        "present_status_online": present_online,
        "quirks_applied": quirks,
    }


def extract_pdu_telemetry(
    pdu_device: Any,
    config_context: dict[str, Any] | None = None,
    vendor_name: str = "",
) -> dict[str, Any] | None:
    """Extract read-only Diode/Assurance telemetry sample attached to a NetBox PDU."""
    cf = getattr(pdu_device, "custom_field_data", None)
    cf_dict = cf if isinstance(cf, dict) else {}
    ctx = config_context if isinstance(config_context, dict) else {}

    raw = (
        ctx.get("wyesim_telemetry")
        or ctx.get("wyesim_diode_telemetry")
        or cf_dict.get("wyesim_telemetry")
        or cf_dict.get("wyesim_diode_telemetry")
    )
    if not isinstance(raw, dict):
        return None

    vendor = str(raw.get("vendor") or vendor_name or "")
    normalized = normalize_vendor_telemetry(vendor, raw)
    if not normalized["phase_amps"] and _as_float(raw.get("total_active_w")) is None:
        return None

    source = str(raw.get("source") or "diode").strip().lower()
    if source not in {"diode", "assurance", "snmp", "redfish", "prometheus", "manual"}:
        source = "diode"

    sample: dict[str, Any] = {
        "pdu_id": f"pdu-{pdu_device.pk}",
        "source": source,
        "captured_at": str(
            raw.get("captured_at") or raw.get("timestamp") or "1970-01-01T00:00:00Z"
        ),
        "phase_amps": normalized["phase_amps"],
    }
    total_w = _as_float(raw.get("total_active_w"))
    if total_w is not None and total_w >= 0:
        sample["total_active_w"] = total_w
    outlet_watts = raw.get("outlet_watts")
    if isinstance(outlet_watts, dict):
        cleaned = {
            str(k): v
            for k, raw_v in outlet_watts.items()
            if (v := _as_float(raw_v)) is not None and v >= 0
        }
        if cleaned:
            sample["outlet_watts"] = cleaned
    return sample
