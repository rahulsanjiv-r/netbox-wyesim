from __future__ import annotations

from dcim.models import PowerPanel, Rack, Site
from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.shortcuts import render
from django.urls import reverse
from django.views import View
from netbox.views import generic
from utilities.views import ViewTab, register_model_view

from .services.topology_extractor import DEFAULT_PLUGIN_SETTINGS


def _resolve_netbox_branch(request) -> str:
    """Resolve active netbox-branching schema identifier from headers, request, session, or query."""
    candidates = [
        request.headers.get("X-NetBox-Branch") if hasattr(request, "headers") else None,
        request.META.get("HTTP_X_NETBOX_BRANCH") if hasattr(request, "META") else None,
        getattr(request, "active_branch", None),
        request.session.get("branch") if hasattr(request, "session") else None,
        request.GET.get("branch") if hasattr(request, "GET") else None,
    ]
    for item in candidates:
        if item is None:
            continue
        schema_id = getattr(item, "schema_id", None)
        value = str(schema_id if schema_id is not None else item).strip()
        if value:
            return value
    return ""


def _plugin_extra_context(request, api_url: str) -> dict:
    plugin_cfg = {
        **DEFAULT_PLUGIN_SETTINGS,
        **(getattr(settings, "PLUGINS_CONFIG", {}).get("netbox_wyesim", {}) or {}),
    }
    return {
        "api_url": api_url,
        "include_planned": bool(plugin_cfg["include_planned_default"]),
        "default_compliance_profile": str(plugin_cfg["default_compliance_profile"]),
        "netbox_branch": _resolve_netbox_branch(request),
    }


@register_model_view(Rack, name="wyesim", path="power-failover")
class RackWyesimTabView(generic.ObjectView):
    """Dedicated 'Power Failover' tab mounted directly on dcim.Rack detail pages."""

    queryset = Rack.objects.all()
    template_name = "netbox_wyesim/rack_wyesim_tab.html"
    tab = ViewTab(
        label="Power Failover",
        weight=9000,
        permission="dcim.view_rack",
        visible=lambda obj: True,
    )

    def get_extra_context(self, request, instance):
        return _plugin_extra_context(
            request,
            reverse("plugins-api:netbox_wyesim-api:rack-topology", kwargs={"pk": instance.pk}),
        )


@register_model_view(PowerPanel, name="wyesim", path="power-failover")
class PowerPanelWyesimTabView(generic.ObjectView):
    """Roll-up 'Power Failover' tab mounted on dcim.PowerPanel detail pages."""

    queryset = PowerPanel.objects.all()
    template_name = "netbox_wyesim/rack_wyesim_tab.html"
    tab = ViewTab(
        label="Power Failover",
        weight=9000,
        permission="dcim.view_powerpanel",
        visible=lambda obj: True,
    )

    def get_extra_context(self, request, instance):
        return _plugin_extra_context(
            request,
            reverse(
                "plugins-api:netbox_wyesim-api:powerpanel-topology",
                kwargs={"pk": instance.pk},
            ),
        )


@register_model_view(Site, name="wyesim", path="power-failover")
class SiteWyesimTabView(generic.ObjectView):
    """Roll-up 'Power Failover' tab mounted on dcim.Site detail pages."""

    queryset = Site.objects.all()
    template_name = "netbox_wyesim/rack_wyesim_tab.html"
    tab = ViewTab(
        label="Power Failover",
        weight=9000,
        permission="dcim.view_site",
        visible=lambda obj: True,
    )

    def get_extra_context(self, request, instance):
        return _plugin_extra_context(
            request,
            reverse("plugins-api:netbox_wyesim-api:site-topology", kwargs={"pk": instance.pk}),
        )


class WyesimOverviewView(LoginRequiredMixin, PermissionRequiredMixin, View):
    """Sidebar overview listing racks visible to the current user."""

    permission_required = "dcim.view_rack"
    template_name = "netbox_wyesim/overview.html"

    def get(self, request):
        racks = Rack.objects.restrict(request.user, "view").select_related("site")
        return render(request, self.template_name, {"racks": racks})
