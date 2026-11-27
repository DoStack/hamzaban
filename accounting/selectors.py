from decimal import Decimal

from django.db.models import Sum

from accounting.models import DepositRequest, Wallet, WithdrawalRequest
from accounting.services import available_balance, held_balance, reconciliation, reserved_amount
from therapy.money import comma_amount


def _plain(currency, amount):
    quantum = Decimal("1") if currency == "IRR" else Decimal("0.01")
    return str(Decimal(amount or 0).quantize(quantum))


def wallet_snapshot(wallet):
    return {
        "id": wallet.pk,
        "owner_type": wallet.owner_type,
        "wallet_type": wallet.wallet_type,
        "currency": wallet.currency,
        "status": wallet.status,
        "posted": _plain(wallet.currency, held_balance(wallet)),
        "available": _plain(wallet.currency, available_balance(wallet)),
        "reserved": _plain(wallet.currency, reserved_amount(wallet)),
    }


def totals_by_currency(wallets):
    buckets = {}
    for wallet in wallets:
        row = buckets.setdefault(wallet.currency, {"posted": Decimal("0"), "available": Decimal("0"), "reserved": Decimal("0")})
        row["posted"] += held_balance(wallet)
        row["available"] += available_balance(wallet)
        row["reserved"] += reserved_amount(wallet)
    return {key: {name: comma_amount(value) for name, value in amounts.items()} for key, amounts in buckets.items()}


def platform_report():
    users = Wallet.objects.filter(owner_type__in=[Wallet.Owner.CLIENT, Wallet.Owner.THERAPIST, Wallet.Owner.CLINIC], wallet_type=Wallet.Kind.MAIN)
    revenue = Wallet.objects.filter(owner_type=Wallet.Owner.PLATFORM, wallet_type=Wallet.Kind.REVENUE)
    unearned = Wallet.objects.filter(owner_type=Wallet.Owner.PLATFORM, wallet_type=Wallet.Kind.CLEARING)
    cash = Wallet.objects.filter(owner_type=Wallet.Owner.SYSTEM, wallet_type=Wallet.Kind.CLEARING)
    payout = Wallet.objects.filter(owner_type=Wallet.Owner.SYSTEM, wallet_type=Wallet.Kind.SETTLEMENT)
    return {
        "user_liabilities": totals_by_currency(users),
        "platform_revenue": totals_by_currency(revenue),
        "unearned": totals_by_currency(unearned),
        "external_clearing": totals_by_currency(cash),
        "payout_clearing": totals_by_currency(payout),
        "pending_deposits": DepositRequest.objects.filter(status=DepositRequest.Status.PENDING).count(),
        "pending_withdrawals": WithdrawalRequest.objects.filter(status=WithdrawalRequest.Status.PENDING).count(),
        "outstanding_payouts": {
            row["currency"]: comma_amount(row["total"])
            for row in WithdrawalRequest.objects.filter(status__in=WithdrawalRequest.RESERVING).values("currency").annotate(total=Sum("amount"))
        },
        "reconciliation_mismatches": reconciliation(),
    }
