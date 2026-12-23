from __future__ import annotations

from dcim.models import Rack
from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.shortcuts import render
from django.views import View
from netbox.views import generic
from utilities.views import ViewTab, register_model_view

from .services.topology_extractor import DEFAULT_PLUGIN_SETTINGS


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
        plugin_cfg = {
            **DEFAULT_PLUGIN_SETTINGS,
            **(getattr(settings, "PLUGINS_CONFIG", {}).get("netbox_wyesim", {}) or {}),
        }
        return {
            "include_planned": bool(plugin_cfg["include_planned_default"]),
            "default_compliance_profile": str(plugin_cfg["default_compliance_profile"]),
        }


class WyesimOverviewView(LoginRequiredMixin, PermissionRequiredMixin, View):
    """Sidebar overview listing racks visible to the current user."""

    permission_required = "dcim.view_rack"
    template_name = "netbox_wyesim/overview.html"

    def get(self, request):
        racks = Rack.objects.restrict(request.user, "view").select_related("site")
        return render(request, self.template_name, {"racks": racks})
