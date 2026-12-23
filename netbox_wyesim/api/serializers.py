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
