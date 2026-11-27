from django.contrib import admin

from clinics.models import Clinic
from clinics.permissions import scope_ids
from therapy.models import TherapistProfile


def clinic_filter(lookup):
    class ClinicListFilter(admin.SimpleListFilter):
        title = "کلینیک"
        parameter_name = "clinic"

        def lookups(self, request, model_admin):
            clinics = Clinic.objects.all()
            ids = scope_ids(request.user)
            if ids is not None:
                clinics = clinics.filter(pk__in=ids)
            return [(clinic.pk, clinic.name) for clinic in clinics]

        def queryset(self, request, queryset):
            if self.value():
                return queryset.filter(**{lookup: self.value()})
            return queryset

    return ClinicListFilter


class ClinicScopedAdminMixin:
    clinic_lookup = "clinic_id__in"

    def clinic_id_of(self, obj):
        return obj.clinic_id

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        ids = scope_ids(request.user)
        if ids is None:
            return queryset
        if not ids:
            return queryset.none()
        return queryset.filter(**{self.clinic_lookup: ids})

    def has_module_permission(self, request):
        ids = scope_ids(request.user)
        if ids is not None:
            return bool(ids)
        return super().has_module_permission(request)

    def has_view_permission(self, request, obj=None):
        ids = scope_ids(request.user)
        if ids is None:
            return super().has_view_permission(request, obj)
        if not ids:
            return False
        if obj is None:
            return True
        return self.clinic_id_of(obj) in ids

    def has_add_permission(self, request):
        if scope_ids(request.user) is not None:
            return False
        return super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        if scope_ids(request.user) is not None:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if scope_ids(request.user) is not None:
            return False
        return super().has_delete_permission(request, obj)

    def get_actions(self, request):
        if scope_ids(request.user) is not None:
            return {}
        return super().get_actions(request)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        ids = scope_ids(request.user)
        if ids is not None:
            if db_field.name == "clinic":
                kwargs["queryset"] = Clinic.objects.filter(pk__in=ids)
            if db_field.name in {"profile", "therapist"}:
                kwargs["queryset"] = TherapistProfile.objects.filter(clinic_id__in=ids)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
