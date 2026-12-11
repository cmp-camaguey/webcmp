"""Reconstruye las membresías de rol/estación a partir de los grants activos.

Es el rollback de ``retire_role_groups`` y ``migrate_role_groups_to_grants``:
cada grant activo vuelve a agregar al usuario a su grupo. Los grupos deben
existir con sus permisos (``create_role_groups`` y ``create_observation_groups``);
si faltan, se crean vacíos y se advierte, porque un grupo sin permisos no
restaura el acceso.
"""

from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand

from apps.meteo.station_roles import group_name as station_group_name
from apps.user_auth.models import ModuleGrant, StationGrant
from apps.user_auth.roles import group_name


class Command(BaseCommand):
    help = 'Reconstruye membresías de rol/estación desde los grants activos'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Imprime el plan sin agregar membresías.',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        added = 0

        module_grants = ModuleGrant.objects.filter(revoked_at__isnull=True).select_related(
            'grantee'
        )
        for grant in module_grants:
            name = group_name(grant.module, grant.level)
            added += self._ensure_membership(grant.grantee, name, dry_run)

        station_grants = StationGrant.objects.filter(revoked_at__isnull=True).select_related(
            'grantee', 'station'
        )
        for grant in station_grants:
            name = station_group_name(grant.station.number, grant.role)
            added += self._ensure_membership(grant.grantee, name, dry_run)

        prefix = 'Plan' if dry_run else 'Resultado'
        self.stdout.write(self.style.SUCCESS(f'{prefix}: {added} membresías.'))
        if dry_run:
            self.stdout.write('Sin escribir: vuelva a ejecutar sin --dry-run.')

    def _ensure_membership(self, user, name, dry_run) -> int:
        group, created = Group.objects.get_or_create(name=name)
        if created:
            self.stderr.write(
                self.style.WARNING(
                    f'{name}: el grupo no existía; se creó sin permisos. '
                    'Ejecute create_role_groups/create_observation_groups.'
                )
            )
        if user.groups.filter(pk=group.pk).exists():
            return 0
        if not dry_run:
            user.groups.add(group)
        return 1
