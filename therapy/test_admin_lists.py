from django.apps import apps
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class AdminListTests(TestCase):
    def test_project_tables_have_search_and_a_filter(self):
        root = get_user_model().objects.create_superuser(
            username="list-root",
            password="Safe-pass-48",
            email="list-root@example.com",
        )
        self.client.force_login(root)
        for app_label in ("accounting", "affiliates", "clinics", "constants", "therapy"):
            for model in apps.get_app_config(app_label).get_models():
                if model not in admin.site._registry:
                    continue
                admin_model = model._meta.model_name
                url = reverse(f"admin:{app_label}_{admin_model}_changelist")
                page = self.client.get(url)
                model_admin = admin.site._registry[model]
                self.assertEqual(page.status_code, 200, url)
                self.assertTrue(model_admin.search_fields, url)
                self.assertContains(page, 'id="searchbar"', msg_prefix=url)
                if model._meta.model_name != "affiliatecode":
                    self.assertTrue(model_admin.list_filter, url)
