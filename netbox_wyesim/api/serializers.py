from rest_framework import serializers


class IntermediateTopologySerializer(serializers.Serializer):
    """Read-only serializer documenting the Intermediate Schema v1.0 response contract."""

    schema_version = serializers.CharField()
    source = serializers.DictField()
    compliance_profile = serializers.CharField()
    ambient_temp_c = serializers.FloatField()
    cable_derating_factor = serializers.FloatField()
    feeds = serializers.ListField(child=serializers.DictField())
    pdus = serializers.ListField(child=serializers.DictField())
    devices = serializers.ListField(child=serializers.DictField())
    unmodeled_nodes = serializers.ListField(child=serializers.DictField())
    warnings = serializers.ListField(child=serializers.DictField())
    advisories = serializers.ListField(child=serializers.DictField())
    telemetry = serializers.ListField(child=serializers.DictField(), required=False, default=list)
    orv3_busbars = serializers.ListField(
        child=serializers.DictField(), required=False, default=list
    )
    cooling_cdus = serializers.ListField(
        child=serializers.DictField(), required=False, default=list
    )


class RollupTopologySerializer(serializers.Serializer):
    """Read-only serializer for PowerPanel and Site multi-rack roll-ups (cursor-paginated)."""

    scope = serializers.CharField()
    scope_id = serializers.IntegerField()
    scope_name = serializers.CharField()
    include_planned = serializers.BooleanField()
    racks = serializers.ListField(child=serializers.DictField())
    total_racks = serializers.IntegerField(required=False)
    next_cursor = serializers.IntegerField(allow_null=True, required=False)
    has_more = serializers.BooleanField(required=False)
    warnings = serializers.ListField(child=serializers.DictField())
