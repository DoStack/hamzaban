from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from unfold.admin import ModelAdmin, TabularInline
from unfold.decorators import display

from clinics.admin_scope import ClinicScopedAdminMixin, clinic_filter
from clinics.models import Clinic, ClinicMembership, ClinicTransfer
from clinics.services import TransferError, transfer_therapist

STATUS_CHIPS = {"ACTIVE": "success", "INACTIVE": "canceled"}


class ReadOnlyInline(TabularInline):
    extra = 0
    can_delete = False
    show_change_link = True

    def has_view_permission(self, request, obj=None):
        parent = self.admin_site._registry[self.parent_model]
        return parent.has_view_permission(request, obj)

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class MembershipInline(TabularInline):
    model = ClinicMembership
    extra = 0
    raw_id_fields = ("user",)
    fields = ("user", "role", "is_active")

    def has_view_permission(self, request, obj=None):
        parent = self.admin_site._registry[self.parent_model]
        return parent.has_view_permission(request, obj)

    def has_add_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


class TransfersOutInline(ReadOnlyInline):
    model = ClinicTransfer
    fk_name = "from_clinic"
    verbose_name_plural = "انتقال‌ها از این کلینیک"
    fields = ("therapist", "to_clinic", "actor", "resolved_future", "created_at")
    readonly_fields = fields


class TransfersInInline(ReadOnlyInline):
    model = ClinicTransfer
    fk_name = "to_clinic"
    verbose_name_plural = "انتقال‌ها به این کلینیک"
    fields = ("therapist", "from_clinic", "actor", "resolved_future", "created_at")
    readonly_fields = fields


@admin.register(Clinic)
class ClinicAdmin(ClinicScopedAdminMixin, ModelAdmin):
    clinic_lookup = "id__in"
    list_display = ("name", "clinic_type", "active_badge", "is_system")
    list_filter = ("clinic_type", "is_active", clinic_filter("id"))
    search_fields = ("name", "slug")
    inlines = (MembershipInline, TransfersOutInline, TransfersInInline)
    readonly_fields = ("created_at", "updated_at")

    def clinic_id_of(self, obj):
        return obj.pk

    @display(description="وضعیت", ordering="is_active", label=STATUS_CHIPS)
    def active_badge(self, obj):
        if obj.is_active:
            return "ACTIVE", "فعال"
        return "INACTIVE", "غیرفعال"

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.is_system:
            return False
        return super().has_delete_permission(request, obj)

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None and obj.is_system:
            fields.extend(["slug", "clinic_type", "is_system", "is_active"])
        return fields


@admin.register(ClinicMembership)
class ClinicMembershipAdmin(ModelAdmin):
    list_display = ("user", "clinic", "role", "is_active", "created_at")
    list_filter = ("is_active", "role", "clinic")
    search_fields = ("user__username", "clinic__name")
    raw_id_fields = ("user", "clinic")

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


@admin.register(ClinicTransfer)
class ClinicTransferAdmin(ModelAdmin):
    list_display = ("therapist", "from_clinic", "to_clinic", "actor", "resolved_future", "created_at")
    list_filter = ("resolved_future", "from_clinic", "to_clinic")
    search_fields = ("therapist__display_name", "from_clinic__name", "to_clinic__name", "actor__username")
    readonly_fields = ("therapist", "from_clinic", "to_clinic", "actor", "resolved_future", "created_at")

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser


def render_transfer(request, profile):
    if not request.user.is_superuser:
        raise PermissionDenied
    clinics = Clinic.objects.exclude(pk=profile.clinic_id).filter(is_active=True)
    error = ""
    if request.method == "POST":
        clinic = clinics.filter(pk=request.POST.get("clinic")).first()
        if clinic is None:
            error = "کلینیک مقصد را انتخاب کنید."
        else:
            try:
                transfer_therapist(
                    profile,
                    clinic,
                    request.user,
                    resolve_future=request.POST.get("resolve_future") == "1",
                )
            except TransferError as exc:
                error = str(exc)
            else:
                return redirect("admin:therapy_therapistprofile_change", profile.pk)
    return render(
        request,
        "admin/clinics/transfer.html",
        {
            **admin.site.each_context(request),
            "profile": profile,
            "clinics": clinics,
            "error": error,
            "title": "انتقال درمانگر",
        },
    )
