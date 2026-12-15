import os

from huey import SqliteHuey

from config import settings

# Por defecto el archivo vive al lado del codigo. `HUEY_DB_PATH` lo mueve: el
# entorno Docker monta el checkout y necesita el `huey.db` en un volumen propio,
# fuera del arbol git. Una ruta absoluta reemplaza a `BASE_DIR`.
HUEY_DB_PATH = settings.BASE_DIR / os.getenv('HUEY_DB_PATH', 'huey.db')

huey = SqliteHuey(
    'web-cmw',
    filename=str(HUEY_DB_PATH),
)
