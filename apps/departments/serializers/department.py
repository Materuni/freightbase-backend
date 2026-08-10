from rest_framework import serializers
from apps.departments.models import Department, JobCategory, DepartmentAssignment


class DepartmentSerializer(serializers.ModelSerializer):
    employee_count = serializers.SerializerMethodField()

    class Meta:
        model = Department
        fields = ["id", "name", "code", "category", "description", "employee_count", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]

    def get_employee_count(self, obj):
        tenant = self.context.get("tenant")
        return obj.get_employee_count(tenant) if tenant else None


class JobCategorySerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source="department.name", read_only=True)

    class Meta:
        model = JobCategory
        fields = ["id", "name", "department", "department_name", "description", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]


class DepartmentAssignmentSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    department_name = serializers.CharField(source="department.name", read_only=True)
    job_category_name = serializers.CharField(source="job_category.name", read_only=True, default=None)

    class Meta:
        model = DepartmentAssignment
        fields = ["id", "user", "username", "department", "department_name", "job_category", "job_category_name"]
        read_only_fields = ["id"]
