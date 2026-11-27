from django.db import migrations


def seed_eur(apps, schema_editor):
    SystemConfig = apps.get_model("constants", "SystemConfig")
    SystemConfig.objects.get_or_create(
        key="USD_TO_EUR_RATE",
        defaults={
            "value": "",
            "value_type": "decimal",
            "description": "نرخ یک دلار به یورو. تا وقتی خالی است کمیسیون یورویی منتظر محاسبه می‌ماند.",
            "category": "affiliate",
        },
    )
    SystemConfig.objects.filter(key="USD_TO_TOMAN_RATE").update(
        description="نرخ یک دلار به تومان. سقف ریالی = سقف دلاری × این نرخ × ۱۰."
    )


class Migration(migrations.Migration):
    dependencies = [
        ("constants", "0002_seed_defaults"),
    ]

    operations = [
        migrations.RunPython(seed_eur, migrations.RunPython.noop),
    ]
