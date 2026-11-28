# data-safety: reviewed: mueve Contract de commercial a legal renombrando tabla y content type; no borra datos
import django.core.validators
import django.db.models.deletion
import uuid
from django.db import migrations, models


def move_contract_content_type(apps, schema_editor):
    ContentType = apps.get_model('contenttypes', 'ContentType')
    db = schema_editor.connection.alias
    ContentType.objects.using(db).filter(app_label='commercial', model='contract').update(
        app_label='legal'
    )


def move_contract_content_type_back(apps, schema_editor):
    ContentType = apps.get_model('contenttypes', 'ContentType')
    db = schema_editor.connection.alias
    ContentType.objects.using(db).filter(app_label='legal', model='contract').update(
        app_label='commercial'
    )


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('commercial', '0003_require_payment_method'),
        ('contenttypes', '0002_remove_content_type_name'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.CreateModel(
                    name='Contract',
                    fields=[
                        (
                            'id',
                            models.BigAutoField(
                                auto_created=True,
                                primary_key=True,
                                serialize=False,
                                verbose_name='ID',
                            ),
                        ),
                        ('record_active', models.BooleanField(default=True, verbose_name='Registro activo')),
                        (
                            'deleted_at',
                            models.DateTimeField(blank=True, null=True, verbose_name='Eliminado en'),
                        ),
                        ('uuid', models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                        ('number', models.CharField(max_length=50, verbose_name='Número de contrato')),
                        ('start_date', models.DateField(verbose_name='Fecha')),
                        (
                            'validity_years',
                            models.PositiveSmallIntegerField(
                                default=2,
                                validators=[django.core.validators.MinValueValidator(1)],
                                verbose_name='Vigencia (años)',
                            ),
                        ),
                        (
                            'customer',
                            models.ForeignKey(
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name='contracts',
                                to='commercial.customer',
                                verbose_name='Cliente',
                            ),
                        ),
                    ],
                    options={
                        'verbose_name': 'Contrato',
                        'verbose_name_plural': 'Contratos',
                        'ordering': ('-start_date',),
                        'permissions': (
                            ('view_contract', 'Ver'),
                            ('add_contract', 'Añadir'),
                            ('change_contract', 'Editar'),
                            ('delete_contract', 'Eliminar'),
                        ),
                        'default_permissions': (),
                    },
                ),
            ],
            database_operations=[
                migrations.RunPython(move_contract_content_type, move_contract_content_type_back),
                migrations.RunSQL(
                    sql='ALTER TABLE "commercial_contract" RENAME TO "legal_contract";',
                    reverse_sql='ALTER TABLE "legal_contract" RENAME TO "commercial_contract";',
                ),
            ],
        ),
    ]
