from rest_framework import serializers

from apps.clearance.models import FileTransfer


class FileTransferSerializer(serializers.ModelSerializer):
    from_user_email = serializers.CharField(source="from_user.email", read_only=True, default=None)
    to_user_email = serializers.CharField(source="to_user.email", read_only=True, default=None)
    from_user_name = serializers.CharField(source="from_user.display_name", read_only=True, default=None)
    to_user_name = serializers.CharField(source="to_user.display_name", read_only=True, default=None)
    from_department_name = serializers.CharField(source="from_department.name", read_only=True, default=None)
    to_department_name = serializers.CharField(source="to_department.name", read_only=True, default=None)

    class Meta:
        model = FileTransfer
        fields = [
            "id", "file", "from_user", "to_user", "from_department", "to_department",
            "transfer_type", "description", "created_at",
            "from_user_email", "to_user_email", "from_user_name", "to_user_name",
            "from_department_name", "to_department_name",
        ]
        read_only_fields = fields
