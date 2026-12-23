PLUGINS = ["netbox_wyesim"]

PLUGINS_CONFIG = {
    "netbox_wyesim": {
        "default_compliance_profile": "NEC_80",
        "default_fallback_watts": 300,
        "default_power_factor": 0.95,
        "default_ambient_temp_c": 35.0,
        "max_pdu_cascade_depth": 8,
        "default_thd_percent": 15.0,
        "include_planned_default": True,
    }
}
