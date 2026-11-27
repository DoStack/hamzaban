from django.contrib import admin
from unfold.admin import ModelAdmin
from unfold.decorators import display

from affiliates.models import AffiliateCode, AffiliateCommission, AffiliateReferral
from affiliates.services import mark_commission_paid

STATUS_CHIPS = {
    "PENDING": "warning",
    "AVAILABLE": "success",
    "PAID": "info",
    "REVERSED": "danger",
}


def _superuser(request):
    return request.user.is_superuser


@admin.register(AffiliateCode)
class AffiliateCodeAdmin(ModelAdmin):
    list_display = ("code", "user")
    search_fields = ("code", "user__username")
    raw_id_fields = ("user",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return _superuser(request)


@admin.register(AffiliateReferral)
class AffiliateReferralAdmin(ModelAdmin):
    list_display = ("affiliate", "referred_client", "referral_code_used", "attribution_source", "created_at")
    list_filter = ("attribution_source",)
    search_fields = ("affiliate__username", "referred_client__username", "referral_code_used")
    raw_id_fields = ("affiliate", "referred_client")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return _superuser(request)


@admin.register(AffiliateCommission)
class AffiliateCommissionAdmin(ModelAdmin):
    list_display = (
        "session",
        "affiliate",
        "commission_amount",
        "commission_currency",
        "status_badge",
        "created_at",
    )
    list_filter = ("status", "commission_currency")
    search_fields = ("affiliate__username", "client__username", "session__id")
    raw_id_fields = ("affiliate", "client", "session", "payment")
    actions = ("mark_paid",)

    @display(description="وضعیت", ordering="status", label=STATUS_CHIPS)
    def status_badge(self, obj):
        label = dict(AffiliateCommission.Status.choices).get(obj.status, obj.status)
        return obj.status, label

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return _superuser(request)

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="علامت پرداخت‌شده")
    def mark_paid(self, request, queryset):
        if not _superuser(request):
            return
        for row in queryset:
            mark_commission_paid(row, request.user)
        self.message_user(request, "کمیسیون‌های قابل پرداخت، پرداخت‌شده شدند.")
