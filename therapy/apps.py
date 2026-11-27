from django.apps import AppConfig


class TherapyConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "therapy"
    verbose_name = "درمان"

    def ready(self):
        from therapy.admin_dates import install_admin_dates
        from therapy.money import install_admin_money

        install_admin_dates()
        install_admin_money()
