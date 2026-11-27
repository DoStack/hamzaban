from django.core.exceptions import ValidationError
from django.db import models

from constants.values import VALUE_TYPES, canonicalize


class SystemConfig(models.Model):
    key = models.SlugField("کلید", max_length=80, unique=True)
    value = models.TextField("مقدار", blank=True)
    value_type = models.CharField("نوع", max_length=16, choices=[(item, item) for item in VALUE_TYPES])
    description = models.TextField("توضیح", blank=True)
    category = models.CharField("دسته", max_length=40, blank=True)
    updated_at = models.DateTimeField("به‌روزرسانی", auto_now=True)

    class Meta:
        verbose_name = "تنظیم سیستم"
        verbose_name_plural = "تنظیم‌های سیستم"
        ordering = ["category", "key"]

    def __str__(self):
        return self.key

    def clean(self):
        try:
            self.value = canonicalize(self.key, self.value_type, self.value)
        except ValueError as error:
            raise ValidationError({"value": str(error)}) from error

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)
        from constants.services import invalidate_config

        invalidate_config(self.key)

    def delete(self, *args, **kwargs):
        key = self.key
        super().delete(*args, **kwargs)
        from constants.services import invalidate_config

        invalidate_config(key)
