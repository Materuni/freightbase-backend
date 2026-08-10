from django.contrib import admin
from apps.departments.models import Department, JobCategory, DepartmentAssignment


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "category", "status")
    list_filter = ("category", "status")
    search_fields = ("name", "code")


@admin.register(JobCategory)
class JobCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "department", "status")
    list_filter = ("department",)


@admin.register(DepartmentAssignment)
class DepartmentAssignmentAdmin(admin.ModelAdmin):
    list_display = ("user", "department", "job_category")
    list_filter = ("department",)
