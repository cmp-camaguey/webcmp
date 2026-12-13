# 053 — Sincronizar el venv del servidor con `uv pip install --exact`

## Motivación

`pip install -r requirements/prod.txt` **instala lo que está listado y nunca
desinstala lo que salió**. Cada vez que un pin desaparece de `requirements/`, el
paquete queda en el venv del servidor para siempre. A los dos años el venv no
reproduce `requirements/` y nadie sabe de dónde salió cada paquete.

El caso concreto: la migración a Django 6.1 sacó `django-csp` de
`requirements/`, pero siguió instalado. Se resolvió a mano con un
`pip uninstall -y django-csp` antes de que producción fuera real. Como
procedimiento de producción no sirve: depende de que alguien se acuerde.

El problema de fondo no es un paquete: es que el venv **deriva**.

## Solución

Los tres puntos que instalan dependencias pasan a `uv pip install --exact`, que
instala desde el archivo y **elimina lo que no está listado**:

1. `deploy/install.sh`, paso 25 (instalación inicial).
2. `deploy/deploy.sh`, paso 2 (cada deploy).
3. `deploy/deploy.sh`, `rollback()` (vuelta atrás).

Los tres con la **misma herramienta**. Si el deploy usa una y el rollback otra,
el set reconstruido no coincide con el que había antes del deploy, que es
exactamente lo que un rollback tiene que restaurar.

`uv` se instala en un venv propio (`/opt/webcmp-uv`) versionado con un pin, no
como dependencia del venv de la aplicación: un binario que vive en el venv es un
binario que la propia poda puede borrar. Se usa el mismo canal de PyPI que ya
funciona en el servidor, con `UV_CACHE_DIR` por el mismo motivo que
`PIP_CACHE_DIR` (la cuenta de servicio no tiene `home`).

## Criterios de aceptación

- Un paquete ausente de `requirements/prod.txt` deja de estar instalado después
  del deploy, sin intervención manual.
- Los tres puntos instalan con el mismo comando y la misma ruta de binario.
- `uv pip check` reporta el venv compatible después de instalar.
- El rollback deja el venv con el set exacto del commit anterior.
- `make test-deploy` en verde, con un test que fije el comando y la simetría
  deploy/rollback.
- El operador no necesita `uv` instalado a mano ni un `PATH` especial.

## Fuera de alcance

- `requirements/dev.txt` y el entorno de desarrollo: siguen con pip.
- Generar un lockfile o migrar a `pyproject.toml`/workspaces de uv. Los
  requirements pinados siguen siendo la fuente, y Dependabot los actualiza.
