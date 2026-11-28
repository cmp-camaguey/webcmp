# data-safety: reviewed: elimina Contract del estado de commercial; la tabla fue renombrada a legal_contract en legal.0001, sin pérdida de datos
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('commercial', '0003_require_payment_method'),
        ('legal', '0001_initial'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.DeleteModel(
                    name='Contract',
                ),
            ],
            database_operations=[],
        ),
    ]
