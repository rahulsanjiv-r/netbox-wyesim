from django.template.loader import render_to_string
from django.urls import reverse

import netbox_wyesim
from netbox_wyesim import urls as plugin_urls
from netbox_wyesim.api import urls as api_urls
from netbox_wyesim.template_content import RackPowerFailoverCard

from .conftest import REGISTERED_MODEL_VIEWS


def test_plugin_config_metadata_and_defaults():
    cfg = netbox_wyesim.config
    assert cfg.name == "netbox_wyesim"
    assert cfg.min_version == "4.5.0"
    assert cfg.base_url == "wyesim"
    assert cfg.default_settings["default_compliance_profile"] == "NEC_80"
    assert cfg.default_settings["max_pdu_cascade_depth"] == 8
    assert cfg.default_settings["include_planned_default"] is True


def test_urls_register_model_view_and_api_namespace():
    assert api_urls.app_name == "netbox_wyesim-api"
    assert len(plugin_urls.urlpatterns) == 1
    registered = [(m.__name__, name, path) for m, name, path, _ in REGISTERED_MODEL_VIEWS]
    assert ("Rack", "wyesim", "power-failover") in registered
    assert ("PowerPanel", "wyesim", "power-failover") in registered
    assert ("Site", "wyesim", "power-failover") in registered
    assert reverse("plugins-api:netbox_wyesim-api:rack-topology", kwargs={"pk": 42}) == (
        "/api/plugins/wyesim/racks/42/topology/"
    )
    assert reverse("plugins-api:netbox_wyesim-api:powerpanel-topology", kwargs={"pk": 7}) == (
        "/api/plugins/wyesim/power-panels/7/topology/"
    )
    assert reverse("plugins-api:netbox_wyesim-api:site-topology", kwargs={"pk": 3}) == (
        "/api/plugins/wyesim/sites/3/topology/"
    )


def test_template_extension_uses_plural_models_iterable():
    assert isinstance(RackPowerFailoverCard.models, list)
    assert "dcim.rack" in RackPowerFailoverCard.models
    assert "dcim.powerpanel" in RackPowerFailoverCard.models
    assert "dcim.site" in RackPowerFailoverCard.models


def test_rack_tab_template_conditional_csp_nonce_and_zero_inline_code():
    class _RackObj:
        pk = 42

    html_with_nonce = render_to_string(
        "netbox_wyesim/rack_wyesim_tab.html",
        {
            "object": _RackObj(),
            "include_planned": True,
            "default_compliance_profile": "NEC_80",
            "csp_nonce": "abc123nonce",
        },
    )
    assert 'nonce="abc123nonce"' in html_with_nonce
    assert 'id="wyesim-root"' in html_with_nonce
    assert 'data-api-url="/api/plugins/wyesim/racks/42/topology/"' in html_with_nonce
    assert "<style" not in html_with_nonce.lower()
    assert "bundle.js" in html_with_nonce

    html_without_nonce = render_to_string(
        "netbox_wyesim/rack_wyesim_tab.html",
        {
            "object": _RackObj(),
            "include_planned": False,
            "default_compliance_profile": "IEC_100",
        },
    )
    assert "nonce=" not in html_without_nonce
    assert 'data-include-planned="false"' in html_without_nonce
    assert 'data-netbox-branch=""' in html_without_nonce

    html_with_branch = render_to_string(
        "netbox_wyesim/rack_wyesim_tab.html",
        {
            "object": _RackObj(),
            "include_planned": True,
            "default_compliance_profile": "NEC_80",
            "netbox_branch": "br-ai-pod",
        },
    )
    assert 'data-netbox-branch="br-ai-pod"' in html_with_branch
