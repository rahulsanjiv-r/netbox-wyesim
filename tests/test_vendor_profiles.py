from netbox_wyesim.services.vendor_profiles import (
    load_pdu_profiles,
    lookup_outlet_mapping,
    match_pdu_profile,
)


def test_loads_all_seven_vendor_profiles_offline():
    data = load_pdu_profiles()
    assert data["schema_version"] == "1.0"
    ids = {p["id"] for p in data["profiles"]}
    assert ids == {
        "apc-apdu11450me",
        "eaton-emab23",
        "legacy-banked-60a",
        "legrand-pxg-3p32a",
        "ocp-orv3-33kw-shelf",
        "raritan-px4",
        "servertech-pro4x",
        "vertiv-geist-gu30009l",
    }


def test_matches_slug_model_and_aliases():
    assert match_pdu_profile(slug="apc-apdu11450me")["id"] == "apc-apdu11450me"
    assert match_pdu_profile(slug="raritan-px3")["id"] == "raritan-px4"
    assert match_pdu_profile(model="Eaton ePDU G3 EMAB23")["id"] == "eaton-emab23"
    assert match_pdu_profile(model="PRO4X", vendor="Server Technology")["id"] == "servertech-pro4x"
    assert match_pdu_profile(model="GU30009L", vendor="Vertiv")["id"] == "vertiv-geist-gu30009l"
    assert match_pdu_profile(model="Xerus PXG", vendor="Legrand")["id"] == "legrand-pxg-3p32a"
    assert match_pdu_profile(slug="unknown-custom-strip") is None


def test_outlet_mapping_resolves_leg_breaker_and_socket():
    profile = match_pdu_profile(slug="raritan-px4")
    o1 = lookup_outlet_mapping(profile, outlet_name="Outlet 1")
    o7 = lookup_outlet_mapping(profile, outlet_name="Outlet 7")
    assert o1 is not None and o1["breaker_id"] == "B1" and o1["leg"] == "L1"
    assert o7 is not None and o7["breaker_id"] == "B2" and o7["leg"] == "L2"
