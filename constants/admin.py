from django.contrib import admin
from unfold.admin import ModelAdmin

from constants.models import SystemConfig


@admin.register(SystemConfig)
class SystemConfigAdmin(ModelAdmin):
    list_display = ("key", "value", "value_type", "category", "updated_at")
    list_filter = ("category", "value_type")
    search_fields = ("key", "description", "value")
    readonly_fields = ("updated_at",)

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
