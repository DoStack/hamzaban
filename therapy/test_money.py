from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounting.services import money
from therapy.factories import make_client, make_profile
from therapy.forms import ReceiptForm
from therapy.models import Booking
from therapy.money import comma_amount


class MoneySeparatorTests(TestCase):
    def test_commas_on_forms_and_admin_lists(self):
        self.assertEqual(comma_amount("1500000.00"), "1,500,000")
        self.assertEqual(comma_amount("10.50"), "10.50")
        form = ReceiptForm({"amount": "1,500.50", "reference": "R-1"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["amount"], Decimal("1500.50"))
        self.assertEqual(money("1,500", "IRR"), Decimal("1500"))
        root = get_user_model().objects.create_superuser(
            username="money-root",
            password="Safe-pass-48",
            email="money-root@example.com",
        )
        self.client.force_login(root)
        profile = make_profile(username="money-therapist", status="APPROVED")
        when = timezone.now()
        Booking.objects.create(
            client=make_client(username="money-client"),
            therapist=profile,
            starts_at=when,
            ends_at=when + timedelta(minutes=30),
            price=Decimal("1500000"),
            currency="IRR",
            status=Booking.Status.CONFIRMED,
        )
        page = self.client.get(reverse("admin:therapy_booking_changelist"))
        self.assertContains(page, "1,500,000")
        add = self.client.get(reverse("admin:accounting_depositrequest_add"))
        self.assertContains(add, "money-input")
