"""Air-gapped loader for bundled vendor PDU outlet-to-phase profiles."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from importlib.resources import files
from typing import Any

_DIGITS_RE = re.compile(r"(\d+)\s*$")


@lru_cache(maxsize=1)
def load_pdu_profiles() -> dict[str, Any]:
    """Load normalized PDU vendor profiles packaged in netbox_wyesim/data/pdu_profiles.json."""
    resource = files("netbox_wyesim.data").joinpath("pdu_profiles.json")
    return json.loads(resource.read_text(encoding="utf-8"))


def match_pdu_profile(
    slug: str | None = None,
    model: str | None = None,
    vendor: str | None = None,
) -> dict[str, Any] | None:
    """Match a NetBox DeviceType against bundled vendor PDU profiles."""
    haystack_parts = [p.strip().lower() for p in (slug or "", model or "", vendor or "") if p]
    if not haystack_parts:
        return None
    slug_low = (slug or "").strip().lower()
    haystack = " ".join(haystack_parts)
    haystack_norm = re.sub(r"[-_]+", " ", haystack)

    profiles: list[dict[str, Any]] = load_pdu_profiles().get("profiles", [])
    # Pass 1: exact id or alias match against slug
    for profile in profiles:
        aliases = [a.lower() for a in profile.get("slugs", [])]
        if slug_low and (slug_low == profile["id"].lower() or slug_low in aliases):
            return profile
    # Pass 2: substring alias match across slug/model/vendor (hyphen/space insensitive)
    for profile in profiles:
        aliases = [a.lower() for a in profile.get("slugs", [])]
        for alias in aliases:
            if not alias:
                continue
            alias_norm = re.sub(r"[-_]+", " ", alias)
            if alias in haystack or alias_norm in haystack_norm:
                return profile
    return None


def _extract_outlet_index(outlet_name: str | None, fallback_index: int | None) -> int | None:
    if fallback_index is not None and fallback_index >= 1:
        return fallback_index
    if not outlet_name:
        return None
    match = _DIGITS_RE.search(outlet_name.strip())
    if match:
        idx = int(match.group(1))
        return idx if idx >= 1 else None
    return None


def lookup_outlet_mapping(
    profile: dict[str, Any] | None,
    outlet_name: str | None = None,
    outlet_index: int | None = None,
) -> dict[str, Any] | None:
    """Resolve an outlet's (leg, breaker_id, socket_type) from a vendor PDU profile."""
    if not profile:
        return None
    outlet_map: list[dict[str, Any]] = profile.get("outlet_map", [])
    if not outlet_map:
        return None

    idx = _extract_outlet_index(outlet_name, outlet_index)
    if idx is not None:
        for entry in outlet_map:
            if entry.get("index") == idx:
                return entry
    if outlet_name:
        low_name = outlet_name.strip().lower()
        for entry in outlet_map:
            if str(entry.get("name", "")).strip().lower() == low_name:
                return entry
    return None
