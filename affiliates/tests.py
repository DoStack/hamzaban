from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from affiliates.models import AffiliateCommission, AffiliateReferral
from affiliates.services import (
    apply_partial_refund,
    attribute_referral,
    earn_commission,
    ensure_code,
    mark_commission_paid,
    period_bounds,
)
from constants.models import SystemConfig
from constants.services import get_config
from therapy.factories import make_client, make_profile
from therapy.models import Booking, ClientProfile, Notification, Receipt
from therapy.services import CancelError, cancel_booking, complete_booking


def set_config(key, value):
    row = SystemConfig.objects.get(key=key)
    row.value = str(value)
    row.save()
    return row


def paid_booking(client, therapist, amount, currency):
    starts = timezone.now() - timedelta(hours=2)
    booking = Booking.objects.create(
        client=client,
        therapist=therapist,
        starts_at=starts,
        ends_at=starts + timedelta(minutes=30),
        status=Booking.Status.CONFIRMED,
        price=Decimal(amount),
        currency=currency,
    )
    Receipt.objects.create(
        booking=booking,
        amount=Decimal(amount),
        reference=f"r-{client.id}-{amount}-{currency}",
        status=Receipt.Status.ACCEPTED,
    )
    return booking


class ConfigTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_defaults_exist_and_are_not_overwritten(self):
        self.assertEqual(get_config("AFFILIATE_COMMISSION_PERCENT"), Decimal("10"))
        self.assertTrue(get_config("AFFILIATE_ENABLED"))
        self.assertIsNone(get_config("USD_TO_TOMAN_RATE"))
        self.assertIsNone(get_config("USD_TO_EUR_RATE"))
        set_config("AFFILIATE_COMMISSION_PERCENT", "20")
        call_command("init_system_config")
        self.assertEqual(get_config("AFFILIATE_COMMISSION_PERCENT"), Decimal("20"))

    def test_percent_and_rate_are_validated(self):
        with self.assertRaises(ValidationError):
            set_config("AFFILIATE_COMMISSION_PERCENT", "101")
        with self.assertRaises(ValidationError):
            set_config("USD_TO_TOMAN_RATE", "0")
        with self.assertRaises(ValidationError):
            set_config("AFFILIATE_MAX_COMMISSION_USD", "-1")

    def test_only_a_superuser_can_open_configuration(self):
        row = SystemConfig.objects.get(key="AFFILIATE_ENABLED")
        staff = get_user_model().objects.create_user(username="staff", password="Safe-pass-48", is_staff=True)
        root = get_user_model().objects.create_superuser(username="root", password="Safe-pass-48", email="root@example.com")
        url = reverse("admin:constants_systemconfig_change", args=[row.pk])
        self.client.force_login(staff)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(root)
        self.assertEqual(self.client.get(url).status_code, 200)


class AffiliateTests(TestCase):
    def setUp(self):
        cache.clear()
        self.therapist = make_profile(status="APPROVED")
        self.affiliate = make_client(username="affiliate", first_name="آیدا")
        self.client_user = make_client(username="client", first_name="مراجع")
        self.code = ensure_code(self.affiliate)

    def test_codes_are_six_random_digits(self):
        self.assertTrue(self.code.code.isdigit())
        self.assertEqual(len(self.code.code), 6)
        self.code.code = "AB12CD"
        self.code.save(update_fields=["code"])
        fresh = ensure_code(self.affiliate)
        self.assertTrue(fresh.code.isdigit())
        self.assertNotEqual(fresh.code, "AB12CD")

    def test_signup_attributes_one_affiliate_and_rejects_self_referral(self):
        landing = self.client.get(reverse("affiliate_ref", args=[self.code.code]))
        self.assertEqual(landing.status_code, 302)
        response = self.client.post(
            reverse("api_register"),
            {
                "first_name": "نوید",
                "username": "navid",
                "phone": "09120000000",
                "email": "navid@example.com",
                "password1": "Safe-pass-48",
                "password2": "Safe-pass-48",
            },
        )
        self.assertEqual(response.status_code, 200)
        created = get_user_model().objects.get(username="navid")
        referral = AffiliateReferral.objects.get(referred_client=created)
        self.assertEqual(referral.affiliate, self.affiliate)
        self.assertEqual(attribute_referral(created, ensure_code(self.client_user).code).pk, referral.pk)
        self.assertIsNone(attribute_referral(self.affiliate, self.code.code))
        self.assertFalse(AffiliateReferral.objects.filter(referred_client=self.affiliate).exists())
        note = Notification.objects.get(user=self.affiliate)
        self.assertEqual(note.title, "ثبت‌نام با کد شما")
        self.assertNotIn("نوید", f"{note.title} {note.body}")
        self.assertNotIn("navid@example.com", note.body)

    def test_register_form_accepts_a_pasted_referral_code(self):
        response = self.client.post(
            reverse("api_register"),
            {
                "first_name": "نوید",
                "username": "pasted-code",
                "phone": "09120000001",
                "email": "pasted@example.com",
                "password1": "Safe-pass-48",
                "password2": "Safe-pass-48",
                "referral_code": self.code.code.lower(),
            },
        )
        self.assertEqual(response.status_code, 200)
        created = get_user_model().objects.get(username="pasted-code")
        referral = AffiliateReferral.objects.get(referred_client=created)
        self.assertEqual(referral.affiliate, self.affiliate)
        self.assertEqual(referral.referral_code_used, self.code.code)

    def test_commission_is_ten_percent_capped_at_one_dollar(self):
        small = paid_booking(self.client_user, self.therapist, "5.00", "USD")
        exact = paid_booking(self.client_user, self.therapist, "10.00", "USD")
        large = paid_booking(self.client_user, self.therapist, "25.00", "USD")
        odd = paid_booking(self.client_user, self.therapist, "1.25", "USD")
        attribute_referral(self.client_user, self.code.code, source="signup")
        self.assertEqual(complete_booking(small).affiliate_commission.commission_amount, Decimal("0.50"))
        self.assertTrue(Notification.objects.filter(user=self.affiliate, title="پاداش همکاری ثبت شد").exists())
        self.assertEqual(complete_booking(exact).affiliate_commission.commission_amount, Decimal("1.00"))
        self.assertEqual(complete_booking(large).affiliate_commission.commission_amount, Decimal("1.00"))
        self.assertEqual(complete_booking(odd).affiliate_commission.commission_amount, Decimal("0.13"))

    def test_toman_uses_the_rate_snapshot_and_later_config_does_not_rewrite_it(self):
        set_config("USD_TO_TOMAN_RATE", "100000")
        attribute_referral(self.client_user, self.code.code, source="signup")
        first = paid_booking(self.client_user, self.therapist, "1000000", "IRR")
        complete_booking(first)
        commission = first.affiliate_commission
        self.assertEqual(commission.commission_amount, Decimal("100000"))
        self.assertEqual(commission.exchange_rate_snapshot, Decimal("100000"))
        set_config("AFFILIATE_COMMISSION_PERCENT", "50")
        set_config("USD_TO_TOMAN_RATE", "50000")
        commission.refresh_from_db()
        self.assertEqual(commission.commission_amount, Decimal("100000"))
        second = paid_booking(self.client_user, self.therapist, "1000000", "IRR")
        complete_booking(second)
        self.assertEqual(second.affiliate_commission.commission_amount, Decimal("500000"))
        self.assertEqual(second.affiliate_commission.commission_percentage_snapshot, Decimal("50"))

    def test_repeat_completion_cancelled_and_unpaid_sessions_do_not_duplicate(self):
        attribute_referral(self.client_user, self.code.code, source="signup")
        booking = paid_booking(self.client_user, self.therapist, "10.00", "USD")
        complete_booking(booking)
        earn_commission(booking)
        self.assertEqual(AffiliateCommission.objects.count(), 1)
        unpaid = paid_booking(self.client_user, self.therapist, "10.00", "USD")
        unpaid.status = Booking.Status.AWAITING
        unpaid.save(update_fields=["status"])
        unpaid.receipt.status = Receipt.Status.SUBMITTED
        unpaid.receipt.save(update_fields=["status"])
        with self.assertRaises(CancelError):
            complete_booking(unpaid)
        cancelled = paid_booking(self.client_user, self.therapist, "10.00", "USD")
        cancelled.status = Booking.Status.AWAITING
        cancelled.save(update_fields=["status"])
        cancelled.receipt.status = Receipt.Status.SUBMITTED
        cancelled.receipt.save(update_fields=["status"])
        cancel_booking(cancelled, enforce_notice=False)
        self.assertEqual(AffiliateCommission.objects.count(), 1)

    def test_full_and_partial_refunds_and_paid_reversal(self):
        attribute_referral(self.client_user, self.code.code, source="signup")
        partial = paid_booking(self.client_user, self.therapist, "10.00", "USD")
        complete_booking(partial)
        apply_partial_refund(partial, "4.00")
        partial.affiliate_commission.refresh_from_db()
        self.assertEqual(partial.affiliate_commission.commission_amount, Decimal("0.40"))
        self.assertEqual(partial.affiliate_commission.status, AffiliateCommission.Status.AVAILABLE)
        paid = paid_booking(self.client_user, self.therapist, "10.00", "USD")
        complete_booking(paid)
        payer = get_user_model().objects.create_superuser(username="payer", password="Safe-pass-48", email="payer@example.com")
        untouched = mark_commission_paid(paid.affiliate_commission, self.affiliate, reference="nope")
        self.assertEqual(untouched.status, AffiliateCommission.Status.AVAILABLE)
        mark_commission_paid(paid.affiliate_commission, payer, reference="PAY-1")
        paid.affiliate_commission.refresh_from_db()
        self.assertEqual(paid.affiliate_commission.paid_by, payer)
        self.assertEqual(paid.affiliate_commission.payout_reference, "PAY-1")
        apply_partial_refund(paid, "0")
        paid.affiliate_commission.refresh_from_db()
        self.assertEqual(paid.affiliate_commission.status, AffiliateCommission.Status.REVERSED)

    def test_missing_rate_keeps_a_pending_commission_until_retry(self):
        from affiliates.services import retry_pending_commissions

        attribute_referral(self.client_user, self.code.code, source="signup")
        booking = paid_booking(self.client_user, self.therapist, "1000000", "IRR")
        completed = complete_booking(booking)
        self.assertEqual(completed.status, Booking.Status.COMPLETED)
        pending = AffiliateCommission.objects.get(session=booking)
        self.assertTrue(pending.awaiting_rate)
        self.assertEqual(pending.status, AffiliateCommission.Status.PENDING)
        set_config("USD_TO_TOMAN_RATE", "100000")
        retry_pending_commissions()
        pending.refresh_from_db()
        self.assertFalse(pending.awaiting_rate)
        self.assertEqual(pending.commission_amount, Decimal("100000"))
        self.assertEqual(AffiliateCommission.objects.filter(session=booking).count(), 1)

    def test_euro_uses_its_own_rate_and_cap(self):
        set_config("USD_TO_EUR_RATE", "0.90")
        attribute_referral(self.client_user, self.code.code, source="signup")
        booking = paid_booking(self.client_user, self.therapist, "20.00", "EUR")
        complete_booking(booking)
        commission = booking.affiliate_commission
        self.assertEqual(commission.commission_amount, Decimal("0.90"))
        self.assertEqual(commission.exchange_rate_snapshot, Decimal("0.90"))

    def test_summary_hides_client_details(self):
        attribute_referral(self.client_user, self.code.code, source="signup")
        complete_booking(paid_booking(self.client_user, self.therapist, "10.00", "USD"))
        self.client.force_login(self.affiliate)
        response = self.client.get(reverse("api_affiliate"))
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["referred_count"], 1)
        self.assertEqual(body["balances"][0]["earned"], "1.00")
        self.assertEqual(body["commissions"][0]["status"], "AVAILABLE")
        self.assertNotIn(self.client_user.email, response.content.decode())
        self.assertNotIn("خلاصه", response.content.decode())
        self.client.logout()
        self.assertEqual(self.client.get(reverse("api_affiliate")).status_code, 401)


class PublicOfferTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_quote_uses_the_configured_cap_and_hides_private_data(self):
        large = self.client.get(reverse("api_affiliate_offer"), {"clients": 20, "sessions": 4, "price": "25", "currency": "USD"})
        body = large.json()
        self.assertEqual(body["commission_per_session"], "1.00")
        self.assertEqual(body["monthly_sessions"], 80)
        self.assertEqual(body["monthly_earnings"], "80.00")
        self.assertNotIn("code", body)
        small = self.client.get(reverse("api_affiliate_offer"), {"clients": 1, "sessions": 1, "price": "5", "currency": "USD"})
        self.assertEqual(small.json()["commission_per_session"], "0.50")
        counted = self.client.get(reverse("api_affiliate_offer"), {"successful_sessions": 20})
        self.assertEqual(counted.json()["successful_sessions"], 20)
        self.assertEqual(counted.json()["earnings"], "20.00")

    def test_toman_quote_waits_for_a_configured_rate(self):
        missing = self.client.get(reverse("api_affiliate_offer"), {"clients": 1, "sessions": 1, "price": "1000000", "currency": "IRR"})
        self.assertEqual(missing.status_code, 400)
        set_config("USD_TO_TOMAN_RATE", "100000")
        quoted = self.client.get(reverse("api_affiliate_offer"), {"clients": 1, "sessions": 1, "price": "1000000", "currency": "IRR"})
        self.assertEqual(quoted.json()["commission_per_session"], "100000")
        self.assertEqual(quoted.json()["commission_per_session_toman"], "10000")
        capped = self.client.get(reverse("api_affiliate_offer"), {"clients": 1, "sessions": 1, "price": "20000000", "currency": "IRR"})
        self.assertEqual(capped.json()["commission_per_session"], "1000000")

    def test_page_is_public_and_register_can_return_there(self):
        page = self.client.get(reverse("affiliate_page"))
        self.assertContains(page, "همکاری در معرفی")
        created = self.client.post(reverse("api_register"), {
            "first_name": "هستی",
            "username": "hasti",
            "email": "hasti@example.com",
            "password1": "Safe-pass-48",
            "password2": "Safe-pass-48",
            "next": "/affiliate/",
        })
        self.assertEqual(created.json()["next"], "/affiliate/")
        self.client.logout()
        blocked = self.client.post(reverse("api_register"), {
            "first_name": "کسری",
            "username": "kasra",
            "email": "kasra@example.com",
            "password1": "Safe-pass-48",
            "password2": "Safe-pass-48",
            "next": "https://evil.example",
        })
        self.assertEqual(blocked.json()["next"], "/profile/")


class AffiliateDashboardTests(TestCase):
    def setUp(self):
        cache.clear()
        self.therapist = make_profile(status="APPROVED")
        self.affiliate = make_client(username="owner", first_name="آیدا")
        self.other = make_client(username="other-owner", first_name="کسری")
        self.client_user = make_client(username="referred", first_name="مراجع‌محرمانه")
        self.client_user.email = "secret-client@example.com"
        self.client_user.save(update_fields=["email"])
        ClientProfile.objects.create(user=self.client_user, phone="09129998877")
        self.code = ensure_code(self.affiliate)
        attribute_referral(self.client_user, self.code.code, source="signup")

    def test_report_hides_people_and_skips_unpaid_or_reversed_income(self):
        paid_booking(self.client_user, self.therapist, "25.00", "USD")
        done = paid_booking(self.client_user, self.therapist, "10.00", "USD")
        complete_booking(done)
        done.summary = "تشخیص محرمانه"
        done.save(update_fields=["summary"])
        refunded = paid_booking(self.client_user, self.therapist, "10.00", "USD")
        complete_booking(refunded)
        apply_partial_refund(refunded, "0")
        partial = paid_booking(self.client_user, self.therapist, "10.00", "USD")
        complete_booking(partial)
        apply_partial_refund(partial, "4.00")
        set_config("USD_TO_TOMAN_RATE", "100000")
        rial = paid_booking(self.client_user, self.therapist, "1000000", "IRR")
        complete_booking(rial)
        self.client.force_login(self.affiliate)
        response = self.client.get(reverse("api_affiliate"))
        body = response.json()
        text = response.content.decode()
        self.assertEqual(body["referral_code"], self.code.code)
        self.assertIn(f"/ref/{self.code.code}/", body["referral_url"])
        self.assertIn("utm_source=client_app", body["referral_url"])
        self.assertEqual(body["total_referrals"], 1)
        self.assertEqual(body["completed_sessions"], 3)
        self.assertEqual(body["confirmed_sessions"], 3)
        usd = next(row for row in body["earnings"] if row["currency"] == "USD")
        irr = next(row for row in body["earnings"] if row["currency"] == "IRR")
        self.assertEqual(usd["earned"], "1.40")
        self.assertEqual(irr["display_earned"], "10000")
        self.assertEqual(irr["display_unit"], "تومان")
        listed = body["referrals"]["results"][0]
        self.assertEqual(listed["status"], "earning")
        self.assertEqual(listed["eligible_sessions"], 3)
        self.assertNotIn("referred_client", listed)
        for secret in ("secret-client@example.com", "09129998877", "مراجع‌محرمانه", "تشخیص محرمانه", self.therapist.display_name):
            self.assertNotIn(secret, text)
        self.client.force_login(self.other)
        foreign = self.client.get(reverse("api_affiliate")).json()
        self.assertNotEqual(foreign["referral_code"], self.code.code)
        self.assertEqual(foreign["total_referrals"], 0)
        self.assertEqual(foreign["referrals"]["results"], [])

    def test_client_page_requires_login(self):
        self.assertEqual(self.client.get(reverse("client_affiliate")).status_code, 302)
        self.client.force_login(self.affiliate)
        page = self.client.get(reverse("client_affiliate"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'id="affiliate-share"')
        self.assertContains(page, self.code.code)

    def test_therapist_account_is_not_sent_home(self):
        self.client.force_login(self.therapist.user)
        page = self.client.get(reverse("client_affiliate"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'data-app="therapist"')
        own = self.client.get(reverse("therapist_affiliate"))
        self.assertEqual(own.status_code, 200)
        self.assertContains(own, 'id="app"')

    def test_period_filter_and_pagination(self):
        start, _end = period_bounds("last")
        old = AffiliateReferral.objects.get(referred_client=self.client_user)
        AffiliateReferral.objects.filter(pk=old.pk).update(created_at=start + timedelta(hours=2))
        self.client.force_login(self.affiliate)
        month = self.client.get(reverse("api_affiliate"), {"period": "month"}).json()
        last = self.client.get(reverse("api_affiliate"), {"period": "last"}).json()
        self.assertEqual(month["total_referrals"], 0)
        self.assertEqual(last["total_referrals"], 1)
        for index in range(20):
            person = make_client(username=f"ref-{index}", first_name=f"نفر{index}")
            attribute_referral(person, self.code.code, source="signup")
        first = self.client.get(reverse("api_affiliate"), {"page": 1}).json()
        second = self.client.get(reverse("api_affiliate"), {"page": 2}).json()
        self.assertEqual(len(first["referrals"]["results"]), 20)
        self.assertEqual(len(second["referrals"]["results"]), 1)
        self.assertEqual(second["referrals"]["page"], 2)
