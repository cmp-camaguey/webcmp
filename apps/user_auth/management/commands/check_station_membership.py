"""Lista usuarios que pertenecen a más de una estación.

La regla es una estación por usuario, pero los grupos viejos y los grants pueden
convivir y describir estaciones distintas. El comando muestra el conflicto y
sale con error con ``--fail`` para usarlo como gate antes de confiar en la
restricción única de ``StationGrant``.
"""

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError

from apps.user_auth import scopes


class Command(BaseCommand):
    help = 'Informa usuarios con más de una estación (grupos o grants)'

    def add_arguments(self, parser):
        parser.add_argument(
            '--fail',
            action='store_true',
            help='Termina con error si encuentra algún usuario en varias estaciones.',
        )

    def handle(self, *args, **options):
        conflicts = 0
        users = User.objects.prefetch_related('groups', 'station_grants').order_by('username')
        for user in users:
            # Se audita lo guardado: una cuenta sin staff conserva sus filas y el
            # conflicto de estaciones sigue siendo un problema de datos.
            stations = scopes.stored_station_grants(user)
            if len(stations) <= 1:
                continue
            conflicts += 1
            detail = ', '.join(
                f'{number} ({"/".join(sorted(roles))})'
                for number, roles in sorted(stations.items())
            )
            self.stdout.write(f'{user.username}: {detail}')

        if not conflicts:
            self.stdout.write(self.style.SUCCESS('Sin usuarios en más de una estación.'))
            return

        message = f'{conflicts} usuario(s) en más de una estación.'
        if options['fail']:
            raise CommandError(message)
        self.stdout.write(self.style.WARNING(message))
