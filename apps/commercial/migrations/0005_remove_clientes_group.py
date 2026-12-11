from django.db import migrations

# data-safety: reviewed: retira el grupo Clientes y sus membresías; el acceso de cliente pasa a derivarse de Customer


def remove_clientes_group(apps, schema_editor):
    """Retira el grupo ``Clientes`` y sus membresías.

    Ser cliente pasa a derivarse de ``Customer``, así que el grupo y su
    ``GroupProfile`` (por CASCADE) dejan de tener sentido.
    """
    Group = apps.get_model('auth', 'Group')
    Customer = apps.get_model('commercial', 'Customer')

    group = Group.objects.filter(name='Clientes').first()
    if group is None:
        return

    customers_with_user = set(
        Customer.objects.exclude(user__isnull=True).values_list('user_id', flat=True)
    )
    orphans = list(
        group.user_set.exclude(pk__in=customers_with_user).values_list('username', flat=True)
    )
    if orphans:
        print(
            'Usuarios que tenían el grupo Clientes sin perfil comercial '
            f'(no pierden acceso, nunca tuvieron uno): {", ".join(sorted(orphans))}'
        )

    group.delete()


class Migration(migrations.Migration):
    dependencies = [
        ('auth', '0012_alter_user_first_name_max_length'),
        ('commercial', '0004_remove_contract'),
    ]

    operations = [
        migrations.RunPython(remove_clientes_group),
    ]
