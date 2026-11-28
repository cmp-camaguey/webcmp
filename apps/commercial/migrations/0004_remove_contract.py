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
