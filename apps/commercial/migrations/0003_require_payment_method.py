# data-safety: reviewed: backfill payment_method null/vacío a 'transfer' antes de hacerlo obligatorio
from django.db import migrations, models


def fill_payment_method(apps, schema_editor):
    ServiceSubscription = apps.get_model('commercial', 'ServiceSubscription')
    ServiceSubscription.objects.filter(payment_method__isnull=True).update(payment_method='transfer')
    ServiceSubscription.objects.filter(payment_method='').update(payment_method='transfer')


class Migration(migrations.Migration):

    dependencies = [
        ('commercial', '0002_add_service_catalog_fields'),
    ]

    operations = [
        migrations.RunPython(fill_payment_method, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='servicesubscription',
            name='payment_method',
            field=models.CharField(
                choices=[('qr', 'Pago por Código QR'), ('transfer', 'Transferencia Bancaria'), ('presencial', 'Pago Presencial')],
                max_length=20,
                verbose_name='Método de pago',
            ),
        ),
    ]
