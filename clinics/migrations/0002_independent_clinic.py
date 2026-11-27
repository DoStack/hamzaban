from django.db import migrations


def seed_independent(apps, schema_editor):
    Clinic = apps.get_model("clinics", "Clinic")
    Clinic.objects.get_or_create(
        slug="independent-practitioners",
        defaults={
            "name": "درمانگران مستقل",
            "description": "Independent Practitioners",
            "clinic_type": "INDEPENDENT",
            "is_system": True,
            "is_active": True,
        },
    )


class Migration(migrations.Migration):
    dependencies = [
        ("clinics", "0001_clinic_and_affiliate_audit"),
    ]

    operations = [
        migrations.RunPython(seed_independent, migrations.RunPython.noop),
    ]
