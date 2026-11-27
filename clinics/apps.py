from django.apps import AppConfig


class ClinicsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "clinics"
    verbose_name = "کلینیک‌ها"

    def ready(self):
        from django.db.models.signals import post_migrate

        post_migrate.connect(_ensure_group, dispatch_uid="clinics-admin-group")


def _ensure_group(**kwargs):
    from django.db import connection
    from django.db.utils import OperationalError, ProgrammingError

    from clinics.services import ensure_clinic_admin_group

    existing = set(connection.introspection.table_names())
    if "auth_permission" not in existing or "clinics_clinic" not in existing:
        return
    try:
        ensure_clinic_admin_group()
    except (OperationalError, ProgrammingError):
        return
