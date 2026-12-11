"""Convierte los grupos de rol y estación en ``ModuleGrant`` y ``StationGrant``.

La primera pasada es aditiva: crea grants a partir de los grupos y no toca las
membresías. Así los grants quedan en sombra hasta que la paridad esté verificada
y recién entonces se retiran los grupos.

El nivel de cada grant sale del **nombre** del grupo, no de los permisos que el
grupo tenga hoy: un grupo editado a mano puede tener más permisos de los que su
nivel declara, y eso se reporta para revisión manual en lugar de copiarse en
silencio.
"""

from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand

from apps.meteo.models import Station
from apps.meteo.station_roles import (
    ROLE_CHIEF,
    ROLE_OBSERVER,
    ROLE_PERMISSION_CODES,
    ROLE_REVIEWER,
    parse_group_name,
)
from apps.user_auth.models import ModuleGrant, StationGrant
from apps.user_auth.roles import (
    LEVELS,
    MODULES,
    group_name,
    migrated_model_keys,
    schema_permissions,
)

ROLE_RANK = {ROLE_OBSERVER: 1, ROLE_REVIEWER: 2, ROLE_CHIEF: 3}


class Command(BaseCommand):
    help = 'Crea ModuleGrant y StationGrant a partir de los grupos de rol y estación'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Imprime el plan sin escribir grants',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        migrated = migrated_model_keys()

        module_plan: dict[tuple[int, str], str] = {}
        # Un usuario pertenece a una sola estación. Si sus grupos dicen otra
        # cosa, se conserva el rol más alto y se reporta el conflicto: el
        # comando no puede adivinar cuál estación debe ganar.
        station_plan: dict[int, tuple[int, str]] = {}
        warnings = 0

        for module in MODULES:
            for level in LEVELS:
                group = Group.objects.filter(name=group_name(module, level)).first()
                if group is None:
                    continue
                warnings += self._check_divergence(
                    group,
                    set(schema_permissions(module, level, migrated)),
                    f'{module} - {level}',
                )
                for user_id in group.user_set.values_list('id', flat=True):
                    key = (user_id, module)
                    if key not in module_plan or _higher(level, module_plan[key]):
                        module_plan[key] = level

        for group in Group.objects.all():
            parsed = parse_group_name(group.name)
            if parsed is None:
                continue
            number, role = parsed
            warnings += self._check_divergence(
                group,
                {('meteo', code) for code in ROLE_PERMISSION_CODES[role]},
                group.name,
            )
            for user_id in group.user_set.values_list('id', flat=True):
                current = station_plan.get(user_id)
                if current is None:
                    station_plan[user_id] = (number, role)
                    continue
                if current[0] == number:
                    if ROLE_RANK[role] > ROLE_RANK[current[1]]:
                        station_plan[user_id] = (number, role)
                    continue
                warnings += 1
                self.stderr.write(
                    self.style.WARNING(
                        f'Usuario {user_id}: grupos en las estaciones {current[0]} y '
                        f'{number}; se conserva el rol más alto.'
                    )
                )
                if ROLE_RANK[role] > ROLE_RANK[current[1]]:
                    station_plan[user_id] = (number, role)

        created_modules, skipped_modules = self._apply_module_plan(module_plan, dry_run)
        created_stations, skipped_stations = self._apply_station_plan(station_plan, dry_run)

        prefix = 'Plan' if dry_run else 'Resultado'
        self.stdout.write(
            self.style.SUCCESS(
                f'{prefix}: {created_modules} grants de módulo, '
                f'{created_stations} grants de estación; '
                f'{skipped_modules + skipped_stations} ya existían, '
                f'{warnings} divergencias.'
            )
        )
        if dry_run:
            self.stdout.write('Sin escribir: vuelva a ejecutar sin --dry-run.')

    def _check_divergence(self, group: Group, expected: set[tuple[str, str]], label: str) -> int:
        """Reporta permisos del grupo que no coinciden con su nivel."""
        actual = set(group.permissions.values_list('content_type__app_label', 'codename'))
        extra = sorted(actual - expected)
        missing = sorted(expected - actual)
        if not extra and not missing:
            return 0

        self.stderr.write(self.style.WARNING(f'{label}: el grupo no coincide con su nivel.'))
        if extra:
            self.stderr.write(f'  extra: {", ".join(f"{a}.{c}" for a, c in extra)}')
        if missing:
            self.stderr.write(f'  falta: {", ".join(f"{a}.{c}" for a, c in missing)}')
        return 1

    def _apply_module_plan(self, plan: dict[tuple[int, str], str], dry_run: bool):
        created = skipped = 0
        for (user_id, module), level in sorted(plan.items()):
            existing = ModuleGrant.objects.filter(
                grantee_id=user_id, module=module, revoked_at__isnull=True
            ).first()
            if existing is not None:
                skipped += 1
                if existing.level != level:
                    self.stderr.write(
                        self.style.WARNING(
                            f'Usuario {user_id} · {module}: grant activo {existing.level}, '
                            f'el grupo dice {level}; se conserva el grant.'
                        )
                    )
                continue
            created += 1
            if dry_run:
                self.stdout.write(f'  + usuario {user_id} · {module} · {level}')
                continue
            ModuleGrant.objects.create(grantee_id=user_id, module=module, level=level)
        return created, skipped

    def _apply_station_plan(self, plan: dict[int, tuple[int, str]], dry_run: bool):
        created = skipped = 0
        numbers = {number for number, _ in plan.values()}
        stations = {
            station.number: station for station in Station.objects.filter(number__in=numbers)
        }
        for user_id, (number, role) in sorted(plan.items()):
            station = stations.get(number)
            if station is None:
                self.stderr.write(
                    self.style.WARNING(
                        f'Estación {number}: no existe en la base; se omite el grant.'
                    )
                )
                continue
            existing = StationGrant.objects.filter(
                grantee_id=user_id, revoked_at__isnull=True
            ).first()
            if existing is not None:
                skipped += 1
                if (existing.station_id, existing.role) != (station.pk, role):
                    self.stderr.write(
                        self.style.WARNING(
                            f'Usuario {user_id}: grant activo en la estación '
                            f'{existing.station.number} ({existing.role}); '
                            f'el grupo pide {number} ({role}); se conserva el grant.'
                        )
                    )
                continue
            created += 1
            if dry_run:
                self.stdout.write(f'  + usuario {user_id} · estación {number} · {role}')
                continue
            StationGrant.objects.create(grantee_id=user_id, station=station, role=role)
        return created, skipped


def _higher(candidate: str, current: str) -> bool:
    return LEVELS.index(candidate) > LEVELS.index(current)
