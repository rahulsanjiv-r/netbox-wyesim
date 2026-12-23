from __future__ import annotations

from dcim.models import Rack
from django.conf import settings
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..services.topology_extractor import DEFAULT_PLUGIN_SETTINGS, extract_rack_topology
from .serializers import IntermediateTopologySerializer


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None:
        return default
    norm = raw.strip().lower()
    if norm in {"true", "1", "yes", "on"}:
        return True
    if norm in {"false", "0", "no", "off"}:
        return False
    return default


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

        plugin_cfg = {
            **DEFAULT_PLUGIN_SETTINGS,
            **(getattr(settings, "PLUGINS_CONFIG", {}).get("netbox_wyesim", {}) or {}),
        }
        include_planned = _parse_bool(
            request.query_params.get("include_planned"),
            bool(plugin_cfg["include_planned_default"]),
        )

        payload = extract_rack_topology(
            rack,
            request.user,
            include_planned=include_planned,
            plugin_settings=plugin_cfg,
        )
        serializer = IntermediateTopologySerializer(payload)
        return Response(serializer.data)
