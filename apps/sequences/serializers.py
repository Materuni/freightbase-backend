from rest_framework import serializers


class NumberSequenceSerializer(serializers.Serializer):
    key = serializers.CharField(read_only=True)
    label = serializers.CharField(read_only=True)
    year = serializers.IntegerField(read_only=True)
    next_number = serializers.IntegerField(read_only=True)
    next_formatted = serializers.CharField(read_only=True)


class SetNextNumberSerializer(serializers.Serializer):
    year = serializers.IntegerField(required=False, min_value=2000, max_value=2100)
    next_number = serializers.IntegerField(min_value=1)
