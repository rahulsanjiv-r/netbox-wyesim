"""netbox-wyesim: thin read-only NetBox plugin for 3-phase power failover analysis."""

from netbox.plugins import PluginConfig

__version__ = "1.0.0"


class WyesimConfig(PluginConfig):
    name = "netbox_wyesim"
    verbose_name = "Wyesim Power Failover"
    description = (
        "Read-only 3-phase PDU failover, neutral harmonic, and CSP phase-balance "
        "pre-change validation powered by @wyesim/core."
    )
    version = __version__
    author = "rahulsanjiv-r"
    base_url = "wyesim"
    min_version = "4.5.0"
    max_version = "4.99.0"
    default_settings = {
        "default_compliance_profile": "NEC_80",
        "default_fallback_watts": 300,
        "default_power_factor": 0.95,
        "default_ambient_temp_c": 35.0,
        "max_pdu_cascade_depth": 8,
        "default_thd_percent": 15.0,
        "include_planned_default": True,
    }

    def ready(self):
        super().ready()
        # Ensure @register_model_view and PluginTemplateExtension register reliably.
        from . import template_content, views  # noqa: F401


config = WyesimConfig
