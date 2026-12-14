"""Crea el superusuario de desarrollo si todavia no existe.

Lo corre el entrypoint del stack Docker (`docker/entrypoint.sh`) para que un
`up` deje el entorno con un usuario con el que entrar, sin pasos manuales.

Exige `RUN_DEV_SEED=1`, que dice explicitamente que este entorno es desechable.
No alcanza con mirar el perfil: el stack de desarrollo corre `PRODUCTION=1` a
proposito para mostrar el comportamiento real, y el superusuario con contrasena
conocida es correcto ahi y no en un servidor. En produccion el superusuario lo
crea una persona con `createsuperuser`, que pide la contrasena por entrada
estandar y no la deja escrita en ningun archivo.

Idempotente: si el usuario ya existe no lo toca. Cambiar la contrasena de un
usuario existente es una accion deliberada y no un efecto de reiniciar el stack.
"""

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Crea el superusuario de desarrollo desde DJANGO_SUPERUSER_*'

    def add_arguments(self, parser):
        parser.add_argument(
            '--username',
            default=os.environ.get('DJANGO_SUPERUSER_USERNAME', 'admin'),
            help='Usuario a crear. Por defecto DJANGO_SUPERUSER_USERNAME o admin.',
        )
        parser.add_argument(
            '--email',
            default=os.environ.get('DJANGO_SUPERUSER_EMAIL', ''),
            help='Correo del usuario. Por defecto DJANGO_SUPERUSER_EMAIL.',
        )
        parser.add_argument(
            '--password',
            default=os.environ.get('DJANGO_SUPERUSER_PASSWORD'),
            help='Contrasena inicial. Por defecto DJANGO_SUPERUSER_PASSWORD.',
        )

    def handle(self, *args, **options):
        if os.environ.get('RUN_DEV_SEED') != '1':
            raise CommandError(
                'ensure_dev_admin exige RUN_DEV_SEED=1: crea un superusuario con '
                'contrasena conocida y solo vale en un entorno desechable. En '
                'produccion usá `manage.py createsuperuser`.'
            )

        password = options['password']
        if not password:
            raise CommandError(
                'Falta la contrasena: defini DJANGO_SUPERUSER_PASSWORD o pasá --password.'
            )

        user_model = get_user_model()
        username = options['username']
        if user_model.objects.filter(**{user_model.USERNAME_FIELD: username}).exists():
            self.stdout.write(f'  · {username} ya existe: no se toca la contrasena')
            return

        user = user_model(**{user_model.USERNAME_FIELD: username})
        if options['email']:
            user.email = options['email']
        user.set_password(password)
        user.is_staff = True
        user.is_superuser = True
        user.save()

        self.stdout.write(self.style.SUCCESS(f'  · {username} creado como superusuario'))
