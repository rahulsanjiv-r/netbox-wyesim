from __future__ import annotations

from dcim.models import PowerPanel, Rack, Site
from django.conf import settings
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..services.topology_extractor import (
    DEFAULT_PLUGIN_SETTINGS,
    extract_power_panel_rollup,
    extract_rack_topology,
    extract_site_rollup,
)
from .serializers import IntermediateTopologySerializer, RollupTopologySerializer


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None:
        return default
    norm = raw.strip().lower()
    if norm in {"true", "1", "yes", "on"}:
        return True
    if norm in {"false", "0", "no", "off"}:
        return False
    return default


def _parse_int(raw: str | None, default: int | None = None) -> int | None:
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _get_plugin_cfg() -> dict:
    return {
        **DEFAULT_PLUGIN_SETTINGS,
        **(getattr(settings, "PLUGINS_CONFIG", {}).get("netbox_wyesim", {}) or {}),
    }


class RackTopologyAPIView(APIView):
    """Read-only RBAC-safe aggregated endpoint returning Intermediate Schema v1.0."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk: int):
        if not request.user.has_perm("dcim.view_rack"):
            return Response(
                {"detail": "Permission dcim.view_rack is required."},
                status=status.HTTP_403_FORBIDDEN,
            )

        rack = Rack.objects.restrict(request.user, "view").filter(pk=pk).first()
        if rack is None:
            return Response(
                {"detail": "Rack not found or access denied."},
                status=status.HTTP_404_NOT_FOUND,
            )

        plugin_cfg = _get_plugin_cfg()
        include_planned = _parse_bool(
            request.query_params.get("include_planned"),
            bool(plugin_cfg["include_planned_default"]),
        )
        include_telemetry = _parse_bool(
            request.query_params.get("include_telemetry"),
            True,
        )
        payload = extract_rack_topology(
            rack,
            request.user,
            include_planned=include_planned,
            include_telemetry=include_telemetry,
            plugin_settings=plugin_cfg,
        )
        return Response(IntermediateTopologySerializer(payload).data)


class PowerPanelTopologyAPIView(APIView):
    """Read-only RBAC-safe cursor-paginated roll-up endpoint for racks fed by a PowerPanel."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk: int):
        if not request.user.has_perm("dcim.view_powerpanel"):
            return Response(
                {"detail": "Permission dcim.view_powerpanel is required."},
                status=status.HTTP_403_FORBIDDEN,
            )

        panel = PowerPanel.objects.restrict(request.user, "view").filter(pk=pk).first()
        if panel is None:
            return Response(
                {"detail": "PowerPanel not found or access denied."},
                status=status.HTTP_404_NOT_FOUND,
            )

        plugin_cfg = _get_plugin_cfg()
        include_planned = _parse_bool(
            request.query_params.get("include_planned"),
            bool(plugin_cfg["include_planned_default"]),
        )
        include_telemetry = _parse_bool(
            request.query_params.get("include_telemetry"),
            True,
        )
        cursor = _parse_int(request.query_params.get("cursor"), None)
        limit = _parse_int(request.query_params.get("limit"), 50) or 50
        payload = extract_power_panel_rollup(
            panel,
            request.user,
            include_planned=include_planned,
            include_telemetry=include_telemetry,
            cursor=cursor,
            limit=limit,
            plugin_settings=plugin_cfg,
        )
        return Response(RollupTopologySerializer(payload).data)


class SiteTopologyAPIView(APIView):
    """Read-only RBAC-safe cursor-paginated roll-up endpoint for racks in a Site."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk: int):
        if not request.user.has_perm("dcim.view_site"):
            return Response(
                {"detail": "Permission dcim.view_site is required."},
                status=status.HTTP_403_FORBIDDEN,
            )

        site = Site.objects.restrict(request.user, "view").filter(pk=pk).first()
        if site is None:
            return Response(
                {"detail": "Site not found or access denied."},
                status=status.HTTP_404_NOT_FOUND,
            )

        plugin_cfg = _get_plugin_cfg()
        include_planned = _parse_bool(
            request.query_params.get("include_planned"),
            bool(plugin_cfg["include_planned_default"]),
        )
        include_telemetry = _parse_bool(
            request.query_params.get("include_telemetry"),
            True,
        )
        cursor = _parse_int(request.query_params.get("cursor"), None)
        limit = _parse_int(request.query_params.get("limit"), 50) or 50
        payload = extract_site_rollup(
            site,
            request.user,
            include_planned=include_planned,
            include_telemetry=include_telemetry,
            cursor=cursor,
            limit=limit,
            plugin_settings=plugin_cfg,
        )
        return Response(RollupTopologySerializer(payload).data)
