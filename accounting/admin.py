from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from unfold.admin import ModelAdmin
from unfold.decorators import display

from accounting.models import BankAccount, DepositRequest, JournalEntry, JournalLine, RejectionReason, Wallet, WithdrawalRequest
from accounting.permissions import clinic_wallet_ids
from accounting.selectors import platform_report
from accounting.services import (
    AccountingError,
    ensure_wallet,
    approve_deposit,
    approve_withdrawal,
    fail_withdrawal,
    mark_withdrawal_paid,
    reject_deposit,
    reject_withdrawal,
    review_deposit,
    review_withdrawal,
    request_deposit,
    request_withdrawal,
)
from clinics.models import Clinic
from clinics.permissions import scope_ids

CHIPS = {
    "ACTIVE": "success",
    "FROZEN": "danger",
    "CLOSED": "canceled",
    "PENDING": "warning",
    "APPROVED": "success",
    "REJECTED": "danger",
    "CANCELLED": "canceled",
    "PROCESSING": "warning",
    "PAID": "info",
    "FAILED": "danger",
    "POSTED": "info",
    "VERIFIED": "success",
}


def _review_readonly(model, *editable):
    open_fields = {"status", "rejection_reason", *editable}
    return [field.name for field in model._meta.fields if field.name not in open_fields and not field.primary_key]


class _ReviewForm(forms.ModelForm):
    def clean(self):
        cleaned = super().clean()
        new = cleaned.get("status")
        old = self.instance.status if self.instance.pk else None
        if new == "REJECTED" and not cleaned.get("rejection_reason"):
            self.add_error("rejection_reason", "برای رد، یک علت را انتخاب کنید.")
        if old and new != old and new not in self.allowed.get(old, ()):
            self.add_error("status", "این تغییر وضعیت مجاز نیست.")
        if new == "PAID" and "payment_reference" in self.fields and not str(cleaned.get("payment_reference") or "").strip():
            self.add_error("payment_reference", "شماره پیگیری پرداخت لازم است.")
        return cleaned


class DepositReviewForm(_ReviewForm):
    allowed = {
        DepositRequest.Status.PENDING: {
            DepositRequest.Status.APPROVED,
            DepositRequest.Status.REJECTED,
            DepositRequest.Status.CANCELLED,
        },
    }

    class Meta:
        model = DepositRequest
        fields = "__all__"


class WithdrawalReviewForm(_ReviewForm):
    allowed = {
        WithdrawalRequest.Status.PENDING: {
            WithdrawalRequest.Status.APPROVED,
            WithdrawalRequest.Status.REJECTED,
            WithdrawalRequest.Status.CANCELLED,
            WithdrawalRequest.Status.FAILED,
        },
        WithdrawalRequest.Status.APPROVED: {
            WithdrawalRequest.Status.REJECTED,
            WithdrawalRequest.Status.CANCELLED,
            WithdrawalRequest.Status.PROCESSING,
            WithdrawalRequest.Status.PAID,
            WithdrawalRequest.Status.FAILED,
        },
        WithdrawalRequest.Status.PROCESSING: {WithdrawalRequest.Status.PAID, WithdrawalRequest.Status.FAILED},
        WithdrawalRequest.Status.PAID: {WithdrawalRequest.Status.FAILED},
    }

    class Meta:
        model = WithdrawalRequest
        fields = "__all__"


def _change_fields(admin, request, obj):
    names = [field.name for field in admin.model._meta.fields if field.editable and not field.primary_key]
    for name in admin.get_readonly_fields(request, obj):
        if name not in names:
            names.append(name)
    return names


def _clinic_ids(request):
    if request.user.is_superuser:
        return None
    return scope_ids(request.user) or []


@admin.register(Wallet)
class WalletAdmin(ModelAdmin):
    list_display = ("id", "owner_type", "owner_user", "owner_clinic", "wallet_type", "currency", "status_badge", "credit_total", "debit_total")
    list_filter = ("owner_type", "wallet_type", "currency", "status")
    search_fields = ("owner_user__username", "owner_clinic__name")
    readonly_fields = ("credit_total", "debit_total", "created_at", "updated_at", "normal")

    def get_urls(self):
        return [path("report/", self.admin_site.admin_view(self.report_view), name="accounting_wallet_report")] + super().get_urls()

    def report_view(self, request):
        if not request.user.is_superuser:
            raise PermissionDenied
        report = platform_report()
        labels = {"IRR": "تومان", "USD": "دلار", "EUR": "یورو"}

        def rows(bucket):
            return [{"currency": labels.get(code, code), **amounts} for code, amounts in bucket.items()]

        sections = [
            ("بدهی به کاربران", "موجودی کیف مراجع، درمانگر و کلینیک. این مبلغ درآمد هم‌زبان نیست.", rows(report["user_liabilities"])),
            ("درآمد هم‌زبان", "فقط وقتی یک قاعدهٔ تجاری مبلغ را صریحاً به هم‌زبان اختصاص دهد پر می‌شود.", rows(report["platform_revenue"])),
            ("وجوه هنوز کسب‌نشده", "پول دریافت‌شده که هنوز درآمد شناخته نشده است.", rows(report["unearned"])),
            ("تسویهٔ دریافتی", "طرف مقابل واریزهای تأییدشده.", rows(report["external_clearing"])),
            ("تسویهٔ پرداخت", "طرف مقابل برداشت‌های پرداخت‌شده.", rows(report["payout_clearing"])),
        ]
        return render(request, "admin/accounting/report.html", {
            **self.admin_site.each_context(request),
            "sections": sections,
            "pending_deposits": report["pending_deposits"],
            "pending_withdrawals": report["pending_withdrawals"],
            "outstanding": [{"currency": labels.get(code, code), "amount": amount} for code, amount in report["outstanding_payouts"].items()],
            "mismatches": report["reconciliation_mismatches"],
            "title": "گزارش حسابداری",
        })

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_module_permission(self, request):
        return request.user.is_superuser or bool(_clinic_ids(request))

    def has_view_permission(self, request, obj=None):
        if request.user.is_superuser:
            return True
        ids = _clinic_ids(request)
        if obj is None:
            return bool(ids)
        return obj.owner_clinic_id in ids

    def get_queryset(self, request):
        clinics = Clinic.objects.filter(is_system=False, clinic_type=Clinic.Type.STANDARD)
        if not request.user.is_superuser:
            clinics = clinics.filter(pk__in=_clinic_ids(request))
        for clinic in clinics:
            ensure_wallet(Wallet.Owner.CLINIC, clinic=clinic)
        queryset = super().get_queryset(request).select_related("owner_user", "owner_clinic")
        if request.user.is_superuser:
            return queryset
        return queryset.filter(owner_clinic_id__in=_clinic_ids(request))

    @display(description="وضعیت", ordering="status", label=CHIPS)
    def status_badge(self, obj):
        return obj.status, obj.get_status_display()


class _RequestAdmin(ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_superuser or bool(_clinic_ids(request))

    def has_delete_permission(self, request, obj=None):
        return False

    def get_actions(self, request):
        if not request.user.is_superuser:
            return {}
        return super().get_actions(request)


@admin.register(DepositRequest)
class DepositAdmin(_RequestAdmin):
    list_display = ("id", "wallet", "amount", "currency", "status_badge", "created_at")
    list_filter = ("status", "currency", "payment_method")
    search_fields = ("user__username", "bank_reference", "wallet__owner_clinic__name")
    readonly_fields = ("journal_entry", "reviewed_by", "reviewed_at", "created_at")
    actions = ("approve_selected", "reject_selected")
    form = DepositReviewForm

    class Media:
        js = ("js/admin-reject-reason.js",)

    def has_add_permission(self, request):
        return request.user.is_superuser or bool(_clinic_ids(request))

    def get_fields(self, request, obj=None):
        if obj is None:
            return ["wallet", "amount", "description", "bank_reference", "receipt_attachment"]
        return _change_fields(self, request, obj)

    def get_readonly_fields(self, request, obj=None):
        if obj is None:
            return ()
        return _review_readonly(DepositRequest)

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == "rejection_reason":
            kwargs["choices"] = [("", "یک علت را انتخاب کنید")] + list(RejectionReason.choices)
        return super().formfield_for_choice_field(db_field, request, **kwargs)

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        if request.user.is_superuser:
            return True
        if obj is None:
            return bool(_clinic_ids(request))
        return obj.wallet.owner_clinic_id in _clinic_ids(request)

    def get_queryset(self, request):
        queryset = super().get_queryset(request).select_related("wallet")
        if request.user.is_superuser:
            return queryset
        return queryset.filter(wallet__owner_clinic_id__in=_clinic_ids(request))

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "wallet" and not request.user.is_superuser:
            kwargs["queryset"] = Wallet.objects.filter(pk__in=clinic_wallet_ids(request.user) or [])
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if change:
            previous = DepositRequest.objects.get(pk=obj.pk)
            new = form.cleaned_data.get("status")
            if new and new != previous.status:
                review_deposit(previous, request.user, new, form.cleaned_data.get("rejection_reason", ""))
            return
        data = form.cleaned_data
        try:
            created = request_deposit(
                wallet=data["wallet"],
                user=request.user,
                amount=data["amount"],
                currency=data["wallet"].currency,
                receipt=data.get("receipt_attachment"),
                description=data.get("description", ""),
                bank_reference=data.get("bank_reference", ""),
            )
        except AccountingError as error:
            raise PermissionDenied(str(error)) from error
        obj.pk = created.pk

    @display(description="وضعیت", ordering="status", label=CHIPS)
    def status_badge(self, obj):
        return obj.status, obj.get_status_display()

    @admin.action(description="تأیید واریز")
    def approve_selected(self, request, queryset):
        for row in queryset:
            approve_deposit(row, request.user)
        self.message_user(request, "واریزهای قابل تأیید، یک‌بار به کیف اضافه شدند.")

    @admin.action(description="رد واریز")
    def reject_selected(self, request, queryset):
        for row in queryset:
            try:
                reject_deposit(row, request.user, RejectionReason.OTHER)
            except AccountingError:
                continue
        self.message_user(request, "درخواست‌های باز رد شدند.")


@admin.register(WithdrawalRequest)
class WithdrawalAdmin(_RequestAdmin):
    list_display = ("id", "wallet", "amount", "currency", "status_badge", "created_at")
    list_filter = ("status", "currency", "payment_method")
    search_fields = ("requester__username", "payment_reference", "destination_bank_account__iban")
    readonly_fields = ("journal_entry", "reviewed_by", "reviewed_at", "paid_by", "paid_at", "created_at")
    actions = ("approve_selected", "reject_selected", "fail_selected")
    form = WithdrawalReviewForm

    class Media:
        js = ("js/admin-reject-reason.js",)

    def get_urls(self):
        info = self.model._meta.app_label, self.model._meta.model_name
        return [
            path("<path:object_id>/pay/", self.admin_site.admin_view(self.pay_view), name="%s_%s_pay" % info),
        ] + super().get_urls()

    def pay_view(self, request, object_id):
        if not request.user.is_superuser:
            raise PermissionDenied
        row = get_object_or_404(WithdrawalRequest, pk=object_id)
        error = ""
        if request.method == "POST":
            try:
                mark_withdrawal_paid(row, request.user, reference=request.POST.get("reference", ""), receipt=request.FILES.get("receipt"))
            except AccountingError as exc:
                error = str(exc)
            else:
                return redirect("admin:accounting_withdrawalrequest_change", row.pk)
        return render(request, "admin/accounting/pay.html", {**self.admin_site.each_context(request), "row": row, "error": error, "title": "ثبت پرداخت برداشت"})

    def has_add_permission(self, request):
        return request.user.is_superuser or bool(_clinic_ids(request))

    def get_readonly_fields(self, request, obj=None):
        if obj is None:
            return ()
        return _review_readonly(WithdrawalRequest, "payment_reference")

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == "rejection_reason":
            kwargs["choices"] = [("", "یک علت را انتخاب کنید")] + list(RejectionReason.choices)
        return super().formfield_for_choice_field(db_field, request, **kwargs)

    def get_fields(self, request, obj=None):
        if obj is None:
            return ["wallet", "amount", "destination_bank_account"]
        return _change_fields(self, request, obj)

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        if request.user.is_superuser:
            return True
        if obj is None:
            return bool(_clinic_ids(request))
        return obj.wallet.owner_clinic_id in _clinic_ids(request)

    def get_queryset(self, request):
        queryset = super().get_queryset(request).select_related("wallet")
        if request.user.is_superuser:
            return queryset
        return queryset.filter(wallet__owner_clinic_id__in=_clinic_ids(request))

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "wallet" and not request.user.is_superuser:
            kwargs["queryset"] = Wallet.objects.filter(pk__in=clinic_wallet_ids(request.user) or [])
        if db_field.name == "destination_bank_account" and not request.user.is_superuser:
            kwargs["queryset"] = BankAccount.objects.filter(owner_clinic_id__in=_clinic_ids(request))
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if change:
            previous = WithdrawalRequest.objects.get(pk=obj.pk)
            new = form.cleaned_data.get("status")
            if new and new != previous.status:
                review_withdrawal(
                    previous,
                    request.user,
                    new,
                    form.cleaned_data.get("rejection_reason", ""),
                    form.cleaned_data.get("payment_reference", ""),
                )
            return
        data = form.cleaned_data
        try:
            created = request_withdrawal(
                wallet=data["wallet"],
                user=request.user,
                amount=data["amount"],
                currency=data["wallet"].currency,
                bank_account=data["destination_bank_account"],
            )
        except AccountingError as error:
            raise PermissionDenied(str(error)) from error
        obj.pk = created.pk

    @display(description="وضعیت", ordering="status", label=CHIPS)
    def status_badge(self, obj):
        return obj.status, obj.get_status_display()

    @admin.action(description="تأیید برداشت")
    def approve_selected(self, request, queryset):
        for row in queryset:
            try:
                approve_withdrawal(row, request.user)
            except AccountingError:
                continue

    @admin.action(description="رد برداشت و آزاد کردن مبلغ")
    def reject_selected(self, request, queryset):
        for row in queryset:
            try:
                reject_withdrawal(row, request.user, RejectionReason.OTHER)
            except AccountingError:
                continue

    @admin.action(description="اعلام پرداخت ناموفق")
    def fail_selected(self, request, queryset):
        for row in queryset:
            try:
                fail_withdrawal(row, request.user, "پرداخت ناموفق")
            except AccountingError:
                continue


@admin.register(JournalEntry)
class JournalAdmin(ModelAdmin):
    list_display = ("reference", "transaction_type", "status_badge", "source_type", "source_id", "posted_at")
    list_filter = ("transaction_type", "source_type")
    search_fields = ("reference", "idempotency_key", "description", "source_id")

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @display(description="وضعیت", ordering="status", label=CHIPS)
    def status_badge(self, obj):
        return obj.status, obj.get_status_display()


@admin.register(JournalLine)
class JournalLineAdmin(ModelAdmin):
    list_display = ("journal_entry", "wallet", "direction", "amount", "currency")
    list_filter = ("direction", "currency")
    search_fields = ("journal_entry__reference", "wallet__owner_user__username", "wallet__owner_clinic__name")

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(BankAccount)
class BankAccountAdmin(ModelAdmin):
    list_display = ("bank_name", "account_holder_name", "account_number", "card_mask", "iban_mask", "owner_user", "owner_clinic", "active_badge", "status_badge")
    list_filter = ("status", "is_active", "bank")
    search_fields = ("bank_name", "account_holder_name", "account_number", "card_number", "iban", "owner_user__username", "owner_clinic__name")
    exclude = ("is_verified", "bank_name")

    def save_model(self, request, obj, form, change):
        previous = BankAccount.objects.filter(pk=obj.pk).values_list("status", flat=True).first() if change else None
        super().save_model(request, obj, form, change)
        if previous and previous != obj.status:
            from accounting.services import notify_bank_status

            notify_bank_status(obj)

    @display(description="وضعیت", ordering="status", label=CHIPS)
    def status_badge(self, obj):
        return obj.status, obj.get_status_display()

    @display(description="فعال", ordering="is_active", label={"ACTIVE": "success", "INACTIVE": "canceled"})
    def active_badge(self, obj):
        return ("ACTIVE", "فعال") if obj.is_active else ("INACTIVE", "غیرفعال")

    @admin.display(description="کارت")
    def card_mask(self, obj):
        return obj.masked_card()

    @admin.display(description="شبا")
    def iban_mask(self, obj):
        return obj.masked_iban()

    def has_module_permission(self, request):
        return request.user.is_superuser or bool(_clinic_ids(request))

    def has_view_permission(self, request, obj=None):
        if request.user.is_superuser:
            return True
        if obj is None:
            return bool(_clinic_ids(request))
        return obj.owner_clinic_id in _clinic_ids(request)

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if request.user.is_superuser:
            return queryset
        return queryset.filter(owner_clinic_id__in=_clinic_ids(request))

    def has_add_permission(self, request):
        return request.user.is_superuser or bool(_clinic_ids(request))

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False
