from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.deletion import ProtectedError

INDEPENDENT_SLUG = "independent-practitioners"


class ClinicQuerySet(models.QuerySet):
    def delete(self):
        if self.filter(is_system=True).exists():
            raise ProtectedError("کلینیک سیستمی حذف نمی‌شود.", self)
        return super().delete()


class Clinic(models.Model):
    class Type(models.TextChoices):
        STANDARD = "STANDARD", "معمولی"
        INDEPENDENT = "INDEPENDENT", "درمانگران مستقل"

    name = models.CharField("نام", max_length=150)
    slug = models.SlugField("نشانی", max_length=160, unique=True)
    description = models.TextField("توضیح", blank=True)
    clinic_type = models.CharField("نوع", max_length=20, choices=Type.choices, default=Type.STANDARD)
    is_system = models.BooleanField("سیستمی", default=False)
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField("ثبت", auto_now_add=True)
    updated_at = models.DateTimeField("به‌روزرسانی", auto_now=True)

    objects = ClinicQuerySet.as_manager()

    class Meta:
        verbose_name = "کلینیک"
        verbose_name_plural = "کلینیک‌ها"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["is_system"],
                condition=models.Q(is_system=True),
                name="one_system_clinic",
            ),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        self._guard()

    def save(self, *args, **kwargs):
        self._guard()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.is_system:
            raise ProtectedError("کلینیک سیستمی حذف نمی‌شود.", self)
        return super().delete(*args, **kwargs)

    def _guard(self):
        if self.is_system and self.clinic_type != self.Type.INDEPENDENT:
            raise ValidationError("کلینیک سیستمی باید از نوع درمانگران مستقل بماند.")
        if self.pk:
            previous = type(self).objects.filter(pk=self.pk).values("is_system", "slug", "is_active").first()
            if previous and previous["is_system"]:
                if not self.is_active:
                    raise ValidationError("کلینیک درمانگران مستقل غیرفعال نمی‌شود.")
                if self.slug != previous["slug"]:
                    raise ValidationError("نشانی کلینیک سیستمی ثابت است.")
                if self.clinic_type != self.Type.INDEPENDENT:
                    raise ValidationError("نوع کلینیک سیستمی عوض نمی‌شود.")
        if self.is_system and type(self).objects.filter(is_system=True).exclude(pk=self.pk).exists():
            raise ValidationError("فقط یک کلینیک سیستمی مجاز است.")


class ClinicMembership(models.Model):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "مدیر کلینیک"

    clinic = models.ForeignKey(Clinic, on_delete=models.CASCADE, related_name="memberships", verbose_name="کلینیک")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="clinic_memberships",
        verbose_name="کاربر",
    )
    role = models.CharField("نقش", max_length=16, choices=Role.choices, default=Role.ADMIN)
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField("ثبت", auto_now_add=True)

    class Meta:
        verbose_name = "عضویت کلینیک"
        verbose_name_plural = "عضویت‌های کلینیک"
        constraints = [
            models.UniqueConstraint(fields=["clinic", "user"], name="unique_clinic_member"),
        ]

    def __str__(self):
        return f"{self.user_id} @ {self.clinic_id}"

    def clean(self):
        if self.clinic_id and (self.clinic.is_system or self.clinic.clinic_type == Clinic.Type.INDEPENDENT):
            raise ValidationError("درمانگران مستقل مدیر کلینیکی مشترک ندارند.")
        if self.user_id and not self.user.is_staff:
            raise ValidationError("مدیر کلینیک باید دسترسی کارمندی داشته باشد.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class ClinicTransfer(models.Model):
    therapist = models.ForeignKey(
        "therapy.TherapistProfile",
        on_delete=models.PROTECT,
        related_name="clinic_transfers",
        verbose_name="درمانگر",
    )
    from_clinic = models.ForeignKey(
        Clinic,
        on_delete=models.PROTECT,
        related_name="transfers_out",
        verbose_name="از کلینیک",
    )
    to_clinic = models.ForeignKey(
        Clinic,
        on_delete=models.PROTECT,
        related_name="transfers_in",
        verbose_name="به کلینیک",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="clinic_transfers_made",
        verbose_name="انجام‌دهنده",
    )
    resolved_future = models.BooleanField("رزروهای آینده در کلینیک قبلی ماندند", default=False)
    created_at = models.DateTimeField("زمان", auto_now_add=True)

    class Meta:
        verbose_name = "انتقال کلینیک"
        verbose_name_plural = "انتقال‌های کلینیک"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.therapist_id}: {self.from_clinic_id} → {self.to_clinic_id}"
