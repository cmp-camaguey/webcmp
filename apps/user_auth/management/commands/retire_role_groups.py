"""Retira membresías de grupos de rol/estación ya cubiertas por un grant.

La fase 3 suma los grants al alcance, pero los grupos siguen entregando
permisos. Este comando verifica la paridad grants/grupos y, con ``--apply``,
quita solo las membresías que un grant activo ya cubre; las que no tienen grant
se informan y se conservan. Sin ``--apply`` no escribe nada.

Retirar los grupos mientras el admin de usuarios todavía asigna grupos deja el
formulario sin ver el alcance del usuario. Úsalo cuando el alcance se administre
por grants o como paso previo a esa migración.
"""

from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand

from apps.meteo.station_roles import (
    ROLE_CHIEF,
    ROLE_OBSERVER,
    ROLE_REVIEWER,
    parse_group_name,
)
from apps.user_auth.models import ModuleGrant, StationGrant
from apps.user_auth.roles import LEVELS, MODULES, group_name

ROLE_RANK = {ROLE_OBSERVER: 1, ROLE_REVIEWER: 2, ROLE_CHIEF: 3}


class Command(BaseCommand):
    help = 'Verifica paridad grants/grupos y retira membresías cubiertas por un grant'

    def add_arguments(self, parser):
        parser.add_argument(
            '--apply',
            action='store_true',
            help='Quita las membresías cubiertas; sin esta opción solo informa.',
        )

    def handle(self, *args, **options):
        apply = options['apply']
        covered = uncovered = 0

        for module in MODULES:
            for level in LEVELS:
                group = Group.objects.filter(name=group_name(module, level)).first()
                if group is None:
                    continue
                for user in group.user_set.all():
                    if self._module_covered(user, module, level):
                        covered += 1
                        if apply:
                            user.groups.remove(group)
                    else:
                        uncovered += 1
                        self.stderr.write(
                            self.style.WARNING(
                                f'{user.username} · {group.name}: sin grant que lo cubra; '
                                'se conserva.'
                            )
                        )

        for group in Group.objects.all():
            parsed = parse_group_name(group.name)
            if parsed is None:
                continue
            number, role = parsed
            for user in group.user_set.all():
                if self._station_covered(user, number, role):
                    covered += 1
                    if apply:
                        user.groups.remove(group)
                else:
                    uncovered += 1
                    self.stderr.write(
                        self.style.WARNING(
                            f'{user.username} · {group.name}: sin grant que lo cubra; se conserva.'
                        )
                    )

        prefix = 'Retiradas' if apply else 'Cubiertas'
        self.stdout.write(self.style.SUCCESS(f'{prefix}: {covered}; sin grant: {uncovered}.'))
        if not apply:
            self.stdout.write('Sin cambios: vuelva a ejecutar con --apply.')

    def _module_covered(self, user, module, level) -> bool:
        grant = ModuleGrant.objects.filter(
            grantee=user, module=module, revoked_at__isnull=True
        ).first()
        return grant is not None and LEVELS.index(grant.level) >= LEVELS.index(level)

    def _station_covered(self, user, number, role) -> bool:
        grant = StationGrant.objects.filter(
            grantee=user, station__number=number, revoked_at__isnull=True
        ).first()
        return grant is not None and ROLE_RANK[grant.role] >= ROLE_RANK[role]
