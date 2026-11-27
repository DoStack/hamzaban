from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from accounting.models import BankAccount, DepositRequest, JournalEntry, JournalLine, Wallet, WithdrawalRequest
from accounting.permissions import clinic_wallet_ids, owns_wallet
from accounting.providers import PaymentProvider, PaymentUnavailable
from accounting.selectors import platform_report, wallet_snapshot
from accounting.services import (
    AccountingError,
    approve_deposit,
    approve_withdrawal,
    cancel_withdrawal,
    credit_affiliate_commission,
    ensure_wallet,
    fail_withdrawal,
    mark_withdrawal_paid,
    money,
    post_entry,
    reconciliation,
    reject_deposit,
    reject_withdrawal,
    request_deposit,
    request_withdrawal,
    reverse_entry,
    settle_external_receipt,
    transfer_funds,
)
from accounting.tests import open_account, receipt, sample_card, sheba
from clinics.models import Clinic, ClinicMembership
from clinics.permissions import CLINIC_ADMIN_GROUP
from constants.models import SystemConfig
from therapy.choices import MAX_UPLOAD_BYTES
from therapy.factories import make_client, make_profile


def put(key, value):
    SystemConfig.objects.filter(key=key).update(value=value)
    cache.clear()


class CoverageTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_client(username="cover-client")
        self.root = get_user_model().objects.create_superuser(username="cover-root", password="Safe-pass-48", email="cover-root@example.com")
        self.wallet = ensure_wallet(Wallet.Owner.CLIENT, user=self.user, currency="IRR")

    def test_model_rules_and_reports(self):
        with self.assertRaises(ValidationError):
            Wallet(owner_type="NOPE").full_clean()
        with self.assertRaises(ValidationError):
            Wallet(owner_type=Wallet.Owner.CLIENT, owner_user=self.user, owner_clinic_id=1).full_clean()
        with self.assertRaises(ValidationError):
            Wallet(owner_type=Wallet.Owner.CLINIC, owner_user=self.user).full_clean()
        clinic = Clinic.objects.create(name="پوشش", slug="cover-clinic")
        with self.assertRaises(ValidationError):
            Wallet(owner_type=Wallet.Owner.CLINIC, owner_clinic=clinic, owner_user=self.user).full_clean()
        with self.assertRaises(ValidationError):
            Wallet(owner_type=Wallet.Owner.PLATFORM, owner_user=self.user).full_clean()
        from clinics.services import independent_clinic
        with self.assertRaises(ValidationError):
            Wallet(owner_type=Wallet.Owner.CLINIC, owner_clinic=independent_clinic()).full_clean()
        self.assertIn("مراجع", str(self.wallet))
        deposit = approve_deposit(request_deposit(wallet=self.wallet, user=self.user, amount="10000", currency="IRR", receipt=receipt()), self.root)
        entry = deposit.journal_entry
        self.assertIn("HZ-", str(entry))
        with self.assertRaises(ValidationError):
            entry.delete()
        line = entry.lines.first()
        with self.assertRaises(ValidationError):
            line.save()
        with self.assertRaises(ValidationError):
            JournalLine(journal_entry=entry, wallet=self.wallet, direction="DEBIT", amount=0, currency="IRR").save()
        with self.assertRaises(ValidationError):
            BankAccount(owner_user=self.user, owner_clinic=clinic, bank_name="ب", account_holder_name="ح", iban="IR00").full_clean()
        short = BankAccount(owner_user=self.user, bank_name="کوتاه", account_holder_name="ح", iban="IR")
        self.assertEqual(short.masked_iban(), "—")
        self.assertIn("کوتاه", str(short))
        provider = PaymentProvider()
        with self.assertRaises(PaymentUnavailable):
            provider.initiate_payment(None)
        with self.assertRaises(PaymentUnavailable):
            provider.verify_payment(None)
        with self.assertRaises(PaymentUnavailable):
            provider.handle_callback({})
        self.assertEqual(provider.normalize_provider_status("raw"), "UNAVAILABLE")
        self.wallet.credit_total = Decimal("1")
        self.wallet.save(update_fields=["credit_total"])
        self.assertIn(self.wallet.pk, reconciliation())
        self.wallet.credit_total = Decimal("10000")
        self.wallet.save(update_fields=["credit_total"])
        report = platform_report()
        self.assertIn("IRR", report["user_liabilities"])
        self.assertEqual(report["reconciliation_mismatches"], [])
        usd = ensure_wallet(Wallet.Owner.CLIENT, user=self.user, currency="USD")
        self.assertEqual(wallet_snapshot(usd)["available"], "0.00")

    def test_service_edges(self):
        with self.assertRaises(AccountingError):
            money(0, "IRR")
        with self.assertRaises(AccountingError):
            post_entry(transaction_type="X", lines=[(self.wallet, "DEBIT", "1")], idempotency_key="one")
        other = ensure_wallet(Wallet.Owner.CLIENT, user=make_client(username="cover-other"), currency="IRR")
        with self.assertRaises(AccountingError):
            post_entry(transaction_type="X", lines=[(self.wallet, "SIDEWAYS", "1"), (other, "CREDIT", "1")], idempotency_key="side")
        with self.assertRaises(AccountingError):
            post_entry(transaction_type="X", lines=[(self.wallet, "DEBIT", "2"), (other, "CREDIT", "1")], idempotency_key="tilt")
        with self.assertRaises(AccountingError):
            transfer_funds(self.wallet, self.wallet, "1", "IRR", reference="same", idempotency_key="same")
        self.wallet.status = Wallet.Status.FROZEN
        self.wallet.save(update_fields=["status"])
        with self.assertRaises(AccountingError):
            post_entry(transaction_type="X", lines=[(self.wallet, "CREDIT", "1"), (other, "DEBIT", "1")], idempotency_key="frozen")
        self.wallet.status = Wallet.Status.ACTIVE
        self.wallet.save(update_fields=["status"])
        approve_deposit(request_deposit(wallet=self.wallet, user=self.user, amount="8000", currency="IRR", receipt=receipt()), self.root)
        moved = transfer_funds(self.wallet, other, "1000", "IRR", reference="move", idempotency_key="move-1")
        reverse_entry(moved, actor=self.root, idempotency_key="move-back")
        self.assertEqual(reverse_entry(moved, actor=self.root, idempotency_key="move-back-2").transaction_type, "REVERSAL")
        with patch("accounting.services.get_config", side_effect=RuntimeError("down")):
            with self.assertRaises(AccountingError):
                request_deposit(wallet=self.wallet, user=self.user, amount="1", currency="IRR", receipt=receipt())
        put("WALLET_DEPOSIT_ENABLED", "false")
        with self.assertRaises(AccountingError):
            request_deposit(wallet=self.wallet, user=self.user, amount="1", currency="IRR", receipt=receipt())
        put("WALLET_DEPOSIT_ENABLED", "true")
        with self.assertRaises(AccountingError):
            request_deposit(wallet=self.wallet, user=self.user, amount="1", currency="USD", receipt=receipt())
        put("WALLET_MIN_DEPOSIT_IRR", "9000")
        with self.assertRaises(AccountingError):
            request_deposit(wallet=self.wallet, user=self.user, amount="1", currency="IRR", receipt=receipt())
        put("WALLET_MIN_DEPOSIT_IRR", "0")
        with self.assertRaises(AccountingError):
            request_deposit(wallet=self.wallet, user=self.user, amount="1", currency="IRR", receipt=None)
        pending = request_deposit(wallet=self.wallet, user=self.user, amount="1000", currency="IRR", receipt=receipt())
        reject_deposit(pending, self.root, "unreadable")
        with self.assertRaises(AccountingError):
            approve_deposit(pending, self.root)
        with self.assertRaises(AccountingError):
            reject_deposit(pending, self.root, "دوباره")
        posted = request_deposit(wallet=self.wallet, user=self.user, amount="1000", currency="IRR", receipt=receipt())
        approve_deposit(posted, self.root)
        posted.status = DepositRequest.Status.PENDING
        posted.save(update_fields=["status"])
        with self.assertRaises(AccountingError):
            approve_deposit(posted, self.root)
        account = open_account(owner_user=self.user)
        stranger = open_account(owner_user=make_client(username="cover-bank"), holder="دیگر")
        put("WALLET_WITHDRAWAL_ENABLED", "false")
        with self.assertRaises(AccountingError):
            request_withdrawal(wallet=self.wallet, user=self.user, amount="1", currency="IRR", bank_account=account)
        put("WALLET_WITHDRAWAL_ENABLED", "true")
        platform = ensure_wallet(Wallet.Owner.PLATFORM, wallet_type=Wallet.Kind.REVENUE, currency="IRR")
        with self.assertRaises(AccountingError):
            request_withdrawal(wallet=platform, user=self.user, amount="1", currency="IRR", bank_account=account)
        with self.assertRaises(AccountingError):
            request_withdrawal(wallet=self.wallet, user=self.user, amount="1", currency="USD", bank_account=account)
        with self.assertRaises(AccountingError):
            request_withdrawal(wallet=self.wallet, user=self.user, amount="1", currency="IRR", bank_account=stranger)
        put("WALLET_MIN_WITHDRAWAL_IRR", "5000")
        with self.assertRaises(AccountingError):
            request_withdrawal(wallet=self.wallet, user=self.user, amount="1", currency="IRR", bank_account=account)
        put("WALLET_MIN_WITHDRAWAL_IRR", "0")
        put("WALLET_MAX_WITHDRAWAL_IRR", "10")
        with self.assertRaises(AccountingError):
            request_withdrawal(wallet=self.wallet, user=self.user, amount="11", currency="IRR", bank_account=account)
        put("WALLET_MAX_WITHDRAWAL_IRR", "0")
        withdrawal = request_withdrawal(wallet=self.wallet, user=self.user, amount="1000", currency="IRR", bank_account=account)
        with self.assertRaises(AccountingError):
            cancel_withdrawal(withdrawal, make_client(username="cover-nope"))
        cancel_withdrawal(withdrawal, self.user)
        with self.assertRaises(AccountingError):
            approve_withdrawal(withdrawal, self.root)
        fresh = request_withdrawal(wallet=self.wallet, user=self.user, amount="1000", currency="IRR", bank_account=account)
        approve_withdrawal(fresh, self.root)
        with self.assertRaises(AccountingError):
            mark_withdrawal_paid(fresh, self.root, reference="  ")
        fail_withdrawal(fresh, self.root, "قبل از پرداخت")
        self.assertEqual(fail_withdrawal(fresh, self.root).status, WithdrawalRequest.Status.FAILED)
        paid = request_withdrawal(wallet=self.wallet, user=self.user, amount="1000", currency="IRR", bank_account=account)
        approve_withdrawal(paid, self.root)
        mark_withdrawal_paid(paid, self.root, reference="OK")
        with self.assertRaises(AccountingError):
            reject_withdrawal(paid, self.root, "دیر")
        put("WALLET_AFFILIATE_CREDIT_ENABLED", "true")
        with self.assertRaises(AccountingError):
            credit_affiliate_commission(type("C", (), {"pk": 9, "affiliate": self.user, "commission_currency": "IRR", "commission_amount": Decimal("1")})(), actor=self.root)
        put("WALLET_AFFILIATE_CREDIT_ENABLED", "false")
        put("WALLET_BOOKING_SETTLEMENT_ENABLED", "true")
        with self.assertRaises(AccountingError):
            settle_external_receipt(object(), actor=self.root)

    def test_http_wallet(self):
        self.assertEqual(self.client.get(reverse("api_wallet")).status_code, 401)
        self.client.force_login(self.user)
        put("WALLET_ENABLED", "false")
        self.assertEqual(self.client.get(reverse("api_wallet")).status_code, 403)
        put("WALLET_ENABLED", "true")
        self.assertFalse(self.client.get(reverse("api_wallet"), {"currency": "XYZ"}).json()["ok"])
        self.assertFalse(self.client.get(reverse("api_wallet"), {"role": "therapist"}).json()["ok"])
        profile = make_profile(status="APPROVED", username="cover-therapist")
        self.client.force_login(profile.user)
        body = self.client.get(reverse("api_wallet"), {"role": "therapist"}).json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["wallet"]["owner_type"], "THERAPIST")
        self.assertEqual(self.client.get(reverse("therapist_wallet")).status_code, 200)
        self.client.force_login(self.user)
        put("HAMZABAN_BANK_NAME", "بانک نمونه")
        named = self.client.get(reverse("api_wallet")).json()
        self.assertEqual(named["bank_details"]["bank_name"], "بانک نمونه")
        put("HAMZABAN_BANK_NAME", "")
        from constants.services import get_config

        def bank_down(key):
            if key == "HAMZABAN_BANK_NAME":
                raise RuntimeError("down")
            return get_config(key)

        with patch("accounting.views.get_config", side_effect=bank_down):
            self.assertIsNone(self.client.get(reverse("api_wallet")).json()["bank_details"])
        self.assertEqual(self.client.get(reverse("api_wallet_transactions")).json()["transactions"], [])
        denied = self.client.post(reverse("api_wallet_deposits"), {"payment_method": "IPG"})
        self.assertIn("درگاه", denied.json()["message"])
        huge = SimpleUploadedFile("big.png", b"x" * (MAX_UPLOAD_BYTES + 1), content_type="image/png")
        self.assertFalse(self.client.post(reverse("api_wallet_deposits"), {"amount": "1000", "receipt": huge}).json()["ok"])
        bad = SimpleUploadedFile("note.txt", b"hello", content_type="text/plain")
        self.assertFalse(self.client.post(reverse("api_wallet_deposits"), {"amount": "1000", "receipt": bad}).json()["ok"])
        created = self.client.post(reverse("api_wallet_deposits"), {"amount": "1500", "receipt": receipt(), "bank_reference": "B-1"})
        self.assertTrue(created.json()["ok"])
        listed = self.client.get(reverse("api_wallet_deposits")).json()
        self.assertEqual(listed["deposits"][0]["status"], "PENDING")
        deposit = DepositRequest.objects.get(pk=created.json()["id"])
        file_response = self.client.get(reverse("api_wallet_deposit_file", args=[deposit.pk]))
        self.assertEqual(file_response.status_code, 200)
        empty = DepositRequest.objects.create(wallet=self.wallet, user=self.user, amount=1, currency="IRR", payment_method="OFFLINE_BANK_TRANSFER")
        self.assertEqual(self.client.get(reverse("api_wallet_deposit_file", args=[empty.pk])).status_code, 404)
        self.client.force_login(make_client(username="cover-stranger"))
        self.assertEqual(self.client.get(reverse("api_wallet_deposit_file", args=[deposit.pk])).status_code, 403)
        self.client.force_login(self.root)
        self.assertEqual(self.client.get(reverse("api_wallet_deposit_file", args=[deposit.pk])).status_code, 200)
        self.client.force_login(self.user)
        saved = self.client.post(reverse("api_wallet_bank_accounts"), {"bank": "mellat", "account_holder_name": "دارنده", "iban": sheba(), "account_number": "103242000001", "card_number": sample_card(), "is_active": "on"})
        self.assertTrue(saved.json()["ok"])
        self.assertNotIn(sheba(), saved.json()["iban"])
        listed = self.client.get(reverse("api_wallet_bank_accounts")).json()
        self.assertEqual(len(listed["accounts"]), 1)
        self.assertEqual(listed["accounts"][0]["status"], "PENDING")
        self.assertEqual(listed["accounts"][0]["account_number"], "103242000001")
        self.assertTrue(any(bank["code"] == "mellat" for bank in listed["banks"]))
        account_id = saved.json()["id"]
        withdrawn = self.client.post(reverse("api_wallet_withdrawals"), {"amount": "100", "bank_account": account_id})
        self.assertFalse(withdrawn.json()["ok"])
        approve_deposit(deposit, self.root)
        withdrawn = self.client.post(reverse("api_wallet_withdrawals"), {"amount": "100", "bank_account": account_id})
        self.assertTrue(withdrawn.json()["ok"])
        history = self.client.get(reverse("api_wallet_withdrawals")).json()
        self.assertEqual(history["withdrawals"][0]["status"], "PENDING")
        self.assertIn("…", history["withdrawals"][0]["iban"])
        txs = self.client.get(reverse("api_wallet_transactions")).json()["transactions"]
        by_status = {(row["type"], row["status"]) for row in txs}
        self.assertIn(("DEPOSIT", "APPROVED"), by_status)
        self.assertIn(("DEPOSIT", "PENDING"), by_status)
        self.assertIn(("WITHDRAWAL", "PENDING"), by_status)
        approved = next(row for row in txs if row["type"] == "DEPOSIT" and row["status"] == "APPROVED")
        self.assertEqual(approved["effect"], "in")
        self.assertEqual(approved["status_label"], "تأییدشده")
        self.assertFalse(self.client.post(reverse("api_wallet_deposits"), {"amount": "1000"}).json()["ok"])
        self.assertFalse(self.client.get(reverse("api_wallet_transactions"), {"currency": "XYZ"}).json()["ok"])
        self.assertFalse(self.client.post(reverse("api_wallet_bank_accounts"), {"iban": "IR00", "bank": "mellat", "account_holder_name": "ح", "account_number": "1", "card_number": "1"}).json()["ok"])
        self.client.logout()
        self.assertEqual(self.client.get(reverse("api_wallet_transactions")).status_code, 401)
        self.assertEqual(self.client.get(reverse("api_wallet_deposit_file", args=[deposit.pk])).status_code, 401)
        self.assertEqual(self.client.post(reverse("api_wallet_withdrawals"), {}).status_code, 401)
        self.assertEqual(self.client.get(reverse("therapist_wallet")).status_code, 302)
        self.assertTrue(owns_wallet(self.user, ensure_wallet(Wallet.Owner.THERAPIST, user=self.user, currency="IRR")))
        self.assertFalse(owns_wallet(make_client(username="cover-outsider"), self.wallet))
        self.assertTrue(owns_wallet(self.user, self.wallet))
        self.assertIsNone(clinic_wallet_ids(self.root))
        self.assertEqual(clinic_wallet_ids(self.user), [])

    def test_admin_screens(self):
        clinic = Clinic.objects.create(name="کلینیک پوشش", slug="cover-admin-clinic")
        other = Clinic.objects.create(name="کلینیک دیگر", slug="cover-other-clinic")
        own = ensure_wallet(Wallet.Owner.CLINIC, clinic=clinic)
        hidden = ensure_wallet(Wallet.Owner.CLINIC, clinic=other)
        admin = get_user_model().objects.create_user(username="cover-admin", password="Safe-pass-48", is_staff=True, email="cover-admin@example.com")
        admin.groups.add(Group.objects.get_or_create(name=CLINIC_ADMIN_GROUP)[0])
        ClinicMembership.objects.create(clinic=clinic, user=admin)
        clinic_bank = open_account(owner_clinic=clinic, holder="کلینیک")
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse("admin:accounting_wallet_change", args=[own.pk])), "کلینیک پوشش")
        self.assertEqual(self.client.get(reverse("admin:accounting_wallet_change", args=[hidden.pk])).status_code, 302)
        self.assertEqual(self.client.get(reverse("admin:accounting_depositrequest_add")).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:accounting_depositrequest_changelist")).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:accounting_withdrawalrequest_add")).status_code, 200)
        self.assertContains(self.client.get(reverse("admin:accounting_bankaccount_changelist")), "بانک ملت")
        added = self.client.post(reverse("admin:accounting_depositrequest_add"), {"wallet": own.pk, "amount": "2000", "description": "رسید", "bank_reference": "C-1", "receipt_attachment": receipt()})
        self.assertEqual(added.status_code, 302)
        self.assertTrue(DepositRequest.objects.filter(wallet=own, amount=2000).exists())
        self.client.force_login(self.root)
        self.assertContains(self.client.get(reverse("admin:accounting_wallet_report")), "بدهی به کاربران")
        deposit = DepositRequest.objects.get(wallet=own)
        self.client.post(reverse("admin:accounting_depositrequest_changelist"), {"action": "approve_selected", "_selected_action": [deposit.pk]})
        deposit.refresh_from_db()
        self.assertEqual(deposit.status, DepositRequest.Status.APPROVED)
        self.assertEqual(self.client.get(reverse("admin:accounting_wallet_changelist")).status_code, 200)
        self.assertContains(self.client.get(reverse("admin:accounting_depositrequest_changelist")), "تأییدشده")
        self.assertContains(self.client.get(reverse("admin:accounting_depositrequest_change", args=[deposit.pk])), "مبلغ")
        unchanged = self.client.post(reverse("admin:accounting_depositrequest_change", args=[deposit.pk]), {"status": deposit.status, "rejection_reason": ""})
        self.assertEqual(unchanged.status_code, 302)
        pending_review = request_deposit(wallet=own, user=admin, amount="700", currency="IRR", receipt=receipt())
        review_url = reverse("admin:accounting_depositrequest_change", args=[pending_review.pk])
        self.assertContains(self.client.get(review_url), "یک علت را انتخاب کنید")
        missing_reason = self.client.post(review_url, {"status": "REJECTED", "rejection_reason": ""})
        self.assertContains(missing_reason, "برای رد، یک علت را انتخاب کنید.")
        pending_review.refresh_from_db()
        self.assertEqual(pending_review.status, DepositRequest.Status.PENDING)
        self.assertEqual(self.client.post(review_url, {"status": "REJECTED", "rejection_reason": "unreadable"}).status_code, 302)
        pending_review.refresh_from_db()
        self.assertEqual(pending_review.status, DepositRequest.Status.REJECTED)
        self.assertEqual(pending_review.rejection_reason, "unreadable")
        self.assertEqual(self.client.post(reverse("admin:accounting_depositrequest_add"), {"wallet": own.pk, "amount": "0", "receipt_attachment": receipt()}).status_code, 403)
        self.assertContains(self.client.get(reverse("admin:accounting_journalentry_changelist")), "HZ-")
        self.assertEqual(self.client.get(reverse("admin:accounting_journalline_changelist")).status_code, 200)
        rejected = request_deposit(wallet=own, user=admin, amount="500", currency="IRR", receipt=receipt())
        self.client.post(reverse("admin:accounting_depositrequest_changelist"), {"action": "reject_selected", "_selected_action": [rejected.pk]})
        rejected.refresh_from_db()
        self.assertEqual(rejected.status, DepositRequest.Status.REJECTED)
        withdrawal = request_withdrawal(wallet=own, user=admin, amount="300", currency="IRR", bank_account=clinic_bank)
        self.client.post(reverse("admin:accounting_withdrawalrequest_changelist"), {"action": "approve_selected", "_selected_action": [withdrawal.pk]})
        pay = reverse("admin:accounting_withdrawalrequest_pay", args=[withdrawal.pk])
        self.assertContains(self.client.get(pay), "شماره پیگیری")
        self.assertContains(self.client.post(pay, {"reference": ""}), "پیگیری")
        self.assertEqual(self.client.post(pay, {"reference": "BANK-9", "receipt": receipt()}).status_code, 302)
        withdrawal.refresh_from_db()
        self.assertEqual(withdrawal.status, WithdrawalRequest.Status.PAID)
        self.assertContains(self.client.get(reverse("admin:accounting_withdrawalrequest_change", args=[withdrawal.pk])), "مبلغ")
        second = request_withdrawal(wallet=own, user=admin, amount="100", currency="IRR", bank_account=clinic_bank)
        self.client.post(reverse("admin:accounting_withdrawalrequest_changelist"), {"action": "fail_selected", "_selected_action": [second.pk]})
        second.refresh_from_db()
        self.assertEqual(second.status, WithdrawalRequest.Status.FAILED)
        self.client.post(reverse("admin:accounting_withdrawalrequest_changelist"), {"action": "approve_selected", "_selected_action": [second.pk]})
        self.client.post(reverse("admin:accounting_depositrequest_changelist"), {"action": "reject_selected", "_selected_action": [deposit.pk]})
        self.assertEqual(self.client.post(reverse("admin:accounting_withdrawalrequest_add"), {"wallet": own.pk, "amount": "50", "destination_bank_account": clinic_bank.pk}).status_code, 302)
        self.assertEqual(self.client.get(reverse("admin:accounting_bankaccount_changelist")).status_code, 200)
        self.assertTrue(owns_wallet(self.root, own))
        self.client.force_login(admin)
        self.assertEqual(self.client.get(pay).status_code, 403)
        self.assertEqual(self.client.post(reverse("admin:accounting_depositrequest_change", args=[deposit.pk]), {}).status_code, 403)
        self.assertTrue(owns_wallet(admin, own))
        self.assertFalse(owns_wallet(admin, hidden))
        self.assertIn(own.pk, clinic_wallet_ids(admin))
        self.assertTrue(JournalEntry.objects.filter(source_type="deposit").exists())
