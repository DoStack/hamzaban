from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from accounting.models import BankAccount, JournalEntry, JournalLine, Wallet
from accounting.services import (
    AccountingError,
    add_bank_account,
    approve_deposit,
    approve_withdrawal,
    available_balance,
    credit_affiliate_commission,
    ensure_platform_wallets,
    ensure_wallet,
    fail_withdrawal,
    mark_withdrawal_paid,
    reconciliation,
    reject_deposit,
    reject_withdrawal,
    request_deposit,
    notify_bank_status,
    request_withdrawal,
    reverse_entry,
    settle_external_receipt,
    transfer_funds,
)
from clinics.models import Clinic
from clinics.permissions import CLINIC_ADMIN_GROUP
from clinics.services import independent_clinic
from therapy.factories import make_client, make_profile
from therapy.models import Booking, Notification
from therapy.services import complete_booking


def sheba(bank_code="012"):
    account = f"{bank_code}{'0' * 13}103242"
    raw = f"IR00{account}"
    moved = raw[4:] + raw[:4]
    digits = "".join(str(ord(char) - 55) if char.isalpha() else char for char in moved)
    check = 98 - (int(digits) % 97)
    return f"IR{check:02d}{account}"


def sample_card(prefix="610433"):
    from accounting.banks import luhn_ok

    base = f"{prefix}{'0' * (15 - len(prefix))}"
    for digit in range(10):
        candidate = f"{base}{digit}"
        if luhn_ok(candidate):
            return candidate
    raise AssertionError("card")


def open_account(**kwargs):
    fields = {
        "bank": "mellat",
        "holder": "دارنده",
        "iban": sheba(),
        "account_number": "103242000001",
        "card_number": sample_card(),
    }
    fields.update(kwargs)
    return add_bank_account(**fields)


def receipt():
    return SimpleUploadedFile("receipt.png", b"\x89PNG\r\n", content_type="image/png")


class LedgerTests(TestCase):
    def test_wallets_balances_transfers_and_reversal(self):
        user = make_client(username="payer")
        other = make_client(username="payee")
        first = ensure_wallet(Wallet.Owner.CLIENT, user=user, currency="IRR")
        again = ensure_wallet(Wallet.Owner.CLIENT, user=user, currency="IRR")
        self.assertEqual(first.pk, again.pk)
        therapist = ensure_wallet(Wallet.Owner.THERAPIST, user=user, currency="IRR")
        self.assertNotEqual(first.pk, therapist.pk)
        clinic = Clinic.objects.create(name="کلینیک حساب", slug="ledger-clinic")
        clinic_wallet = ensure_wallet(Wallet.Owner.CLINIC, clinic=clinic, currency="IRR")
        self.assertEqual(clinic_wallet.owner_clinic_id, clinic.pk)
        with self.assertRaises(AccountingError):
            ensure_wallet(Wallet.Owner.CLINIC, clinic=independent_clinic(), currency="IRR")
        cash, client = ensure_platform_wallets("IRR")[2], first
        deposit = request_deposit(wallet=client, user=user, amount="250000", currency="IRR", receipt=receipt())
        self.assertEqual(available_balance(client), 0)
        outsider = make_client(username="outsider")
        with self.assertRaises(AccountingError):
            approve_deposit(deposit, outsider)
        approve_deposit(deposit, self._root())
        approve_deposit(deposit, self._root())
        self.assertEqual(Notification.objects.get(user=user, event_key=f"deposit-{deposit.pk}").title, "واریز تأیید شد")
        client.refresh_from_db()
        self.assertEqual(available_balance(client), Decimal("250000"))
        self.assertEqual(JournalEntry.objects.filter(idempotency_key=f"deposit:{deposit.pk}").count(), 1)
        with self.assertRaises(ValidationError):
            JournalEntry.objects.get(idempotency_key=f"deposit:{deposit.pk}").save()
        with self.assertRaises(ValidationError):
            JournalLine.objects.first().delete()
        destination = ensure_wallet(Wallet.Owner.CLIENT, user=other, currency="USD")
        with self.assertRaises(AccountingError):
            transfer_funds(client, destination, "10", "USD", reference="x", idempotency_key="bad-currency")
        moved = transfer_funds(client, ensure_wallet(Wallet.Owner.CLIENT, user=other, currency="IRR"), "50000", "IRR", reference="gift", idempotency_key="gift-1")
        transfer_funds(client, ensure_wallet(Wallet.Owner.CLIENT, user=other, currency="IRR"), "50000", "IRR", reference="gift", idempotency_key="gift-1")
        self.assertEqual(JournalEntry.objects.filter(idempotency_key="gift-1").count(), 1)
        reverse_entry(moved, actor=self._root(), idempotency_key="gift-1-reverse")
        client.refresh_from_db()
        self.assertEqual(available_balance(client), Decimal("250000"))
        self.assertEqual(reconciliation(), [])
        self.assertNotEqual(cash.normal, client.normal)

    def test_withdrawals_reserve_release_and_pay_once(self):
        user = make_client(username="holder")
        root = self._root()
        wallet = ensure_wallet(Wallet.Owner.CLIENT, user=user, currency="IRR")
        approve_deposit(request_deposit(wallet=wallet, user=user, amount="100000", currency="IRR", receipt=receipt()), root)
        account = open_account(owner_user=user)
        self.assertEqual(account.bank_name, "بانک ملت")
        self.assertEqual(account.status, "PENDING")
        self.assertTrue(account.is_active)
        with self.assertRaises(AccountingError):
            open_account(owner_user=user, iban="IR000")
        with self.assertRaises(AccountingError):
            open_account(owner_user=user, card_number=sample_card("603799"))
        with self.assertRaises(AccountingError):
            open_account(owner_user=user, iban=sheba("017"))
        request_withdrawal(wallet=wallet, user=user, amount="100000", currency="IRR", bank_account=account)
        with self.assertRaises(AccountingError):
            request_withdrawal(wallet=wallet, user=user, amount="1", currency="IRR", bank_account=account)
        reject_withdrawal(wallet.withdrawals.get(), root, "other")
        rejected = Notification.objects.get(user=user, event_key=f"withdrawal-{wallet.withdrawals.get().pk}")
        self.assertEqual(rejected.title, "برداشت رد شد")
        self.assertIn("مبلغ دوباره قابل برداشت است", rejected.body)
        account.status = BankAccount.Status.VERIFIED
        account.save(update_fields=["status", "is_verified"])
        notify_bank_status(account)
        self.assertEqual(Notification.objects.get(user=user, event_key=f"bank-{account.pk}").title, "حساب بانکی تأیید شد")
        self.assertEqual(available_balance(wallet), Decimal("100000"))
        withdrawal = request_withdrawal(wallet=wallet, user=user, amount="40000", currency="IRR", bank_account=account)
        self.assertEqual(available_balance(wallet), Decimal("60000"))
        with self.assertRaises(AccountingError):
            mark_withdrawal_paid(withdrawal, root, reference="PAY-1")
        approve_withdrawal(withdrawal, root)
        paid = mark_withdrawal_paid(withdrawal, root, reference="PAY-1", receipt=receipt())
        again = mark_withdrawal_paid(paid, root, reference="PAY-1")
        self.assertEqual(paid.journal_entry_id, again.journal_entry_id)
        wallet.refresh_from_db()
        self.assertEqual(available_balance(wallet), Decimal("60000"))
        fail_withdrawal(paid, root, "برگشت بانک")
        wallet.refresh_from_db()
        self.assertEqual(available_balance(wallet), Decimal("100000"))
        with self.assertRaises(AccountingError):
            mark_withdrawal_paid(withdrawal, user, reference="NO")

    def test_user_hides_their_bank_account_without_removing_the_row(self):
        user = make_client(username="bank-hide")
        other = make_client(username="bank-other")
        account = open_account(owner_user=user)
        self.client.force_login(user)
        created = self.client.post(reverse("api_wallet_bank_accounts"), {
            "bank": "mellat",
            "account_holder_name": "دارنده",
            "iban": sheba(),
            "account_number": "103242000002",
            "card_number": sample_card(),
        })
        self.assertTrue(created.json()["ok"])
        visible = self.client.get(reverse("api_wallet_bank_accounts")).json()["accounts"]
        self.assertEqual(len(visible), 2)
        hidden = self.client.post(reverse("api_wallet_bank_accounts"), {"action": "delete", "id": account.pk})
        self.assertTrue(hidden.json()["ok"])
        account.refresh_from_db()
        self.assertFalse(account.is_active)
        self.assertTrue(BankAccount.objects.filter(pk=account.pk).exists())
        self.assertEqual(len(self.client.get(reverse("api_wallet_bank_accounts")).json()["accounts"]), 1)
        self.client.force_login(other)
        denied = self.client.post(reverse("api_wallet_bank_accounts"), {"action": "delete", "id": created.json()["id"]})
        self.assertFalse(denied.json()["ok"])
        self.assertTrue(BankAccount.objects.get(pk=created.json()["id"]).is_active)

    def test_permissions_and_existing_flows_do_not_post_money(self):
        owner = make_client(username="owner-wallet")
        stranger = make_client(username="stranger-wallet")
        ensure_wallet(Wallet.Owner.CLIENT, user=owner, currency="IRR")
        self.client.force_login(stranger)
        body = self.client.get(reverse("api_wallet")).json()
        self.assertEqual(body["wallet"]["available"], "0")
        self.assertEqual(body["wallet"]["pending"], "0")
        self.assertNotEqual(body["wallet"]["id"], Wallet.objects.get(owner_user=owner, owner_type="CLIENT").pk)
        self.client.force_login(owner)
        self.assertEqual(self.client.get(reverse("client_wallet")).status_code, 200)
        from datetime import timedelta

        from django.utils import timezone

        profile = make_profile(status="APPROVED", username="wallet-therapist")
        when = timezone.now() - timedelta(hours=3)
        booking = Booking.objects.create(
            client=owner,
            therapist=profile,
            starts_at=when,
            ends_at=when + timedelta(minutes=30),
            status=Booking.Status.CONFIRMED,
            price=Decimal("500000"),
            currency="IRR",
        )
        complete_booking(booking)
        self.assertFalse(JournalEntry.objects.exists())
        with self.assertRaises(AccountingError):
            credit_affiliate_commission(type("C", (), {"pk": 1, "affiliate": owner, "commission_currency": "IRR", "commission_amount": Decimal("1")})(), actor=self._root())
        with self.assertRaises(AccountingError):
            settle_external_receipt(booking, actor=self._root())
        clinic = Clinic.objects.create(name="کلینیک دیده", slug="seen-clinic")
        hidden = Clinic.objects.create(name="کلینیک پنهان", slug="hidden-clinic")
        ensure_wallet(Wallet.Owner.CLINIC, clinic=clinic)
        ensure_wallet(Wallet.Owner.CLINIC, clinic=hidden)
        admin = get_user_model().objects.create_user(username="clinic-wallet", password="Safe-pass-48", is_staff=True, email="clinic-wallet@example.com")
        admin.groups.add(Group.objects.get_or_create(name=CLINIC_ADMIN_GROUP)[0])
        from clinics.models import ClinicMembership
        ClinicMembership.objects.create(clinic=clinic, user=admin)
        self.client.force_login(admin)
        page = self.client.get(reverse("admin:accounting_wallet_changelist"))
        self.assertContains(page, "کلینیک دیده")
        self.assertNotContains(page, "کلینیک پنهان")
        self.assertEqual(self.client.get(reverse("admin:accounting_journalentry_changelist")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:accounting_wallet_report")).status_code, 403)

    def _root(self):
        self._roots = getattr(self, "_roots", 0) + 1
        return get_user_model().objects.create_superuser(
            username=f"root-{self._roots}",
            password="Safe-pass-48",
            email=f"root-{self._roots}@example.com",
        )
