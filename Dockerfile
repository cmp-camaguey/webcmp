# Imagen del perfil `local-prod`: reproduce en una maquina de desarrollo lo que el
# servidor corre con systemd. NO es el artefacto de produccion: ahi sigue mandando
# `deploy/`, y este archivo no lo reemplaza. Ver docs/4-entorno-docker.md.
#
# El codigo NO viaja dentro del artefacto final: compose lo monta en `/app` para
# que un `.py` editado no exija rebuild. La capa `COPY . /app` existe para que la
# imagen arranque sola y para que los volumenes nombrados (`staticfiles`, `media`)
# nazcan con el dueno correcto al inicializarse.

FROM python:3.14-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MPLCONFIGDIR=/app/.cache/matplotlib

# WeasyPrint carga Pango y HarfBuzz por cffi: si faltan, el import funciona y el
# PDF explota despues, en tiempo de ejecucion. `build-essential` solo hace falta
# para compilar los pins que no traen rueda, y se retira en la misma capa.
# `git` y `ca-certificates` no son para el build: el boton "Actualizar" del
# panel consulta la version con `git ls-remote` sobre HTTPS. Sin el binario,
# `build_state()` responde "git no está instalado en el servidor" y el panel no
# puede comparar con lo desplegado. `deploy/install.sh` los instala en el
# servidor por el mismo motivo.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        pkg-config \
        git \
        ca-certificates \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        libharfbuzz0b \
        libharfbuzz-subset0 \
        libffi8 \
        libcairo2 \
        libgdk-pixbuf-2.0-0 \
        fonts-dejavu-core \
        shared-mime-info \
        openssl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Las dependencias van antes que el codigo: un cambio de `.py` no invalida la capa
# de pip, que es la cara del build. `pip check` convierte un conflicto de pins en
# un fallo de build y no en un ImportError en el arranque.
COPY requirements/base.txt requirements/prod.txt /tmp/requirements/
RUN pip install -r /tmp/requirements/prod.txt \
    && pip check \
    && rm -rf /tmp/requirements \
    && apt-get purge -y --auto-remove build-essential pkg-config

COPY . /app
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh

RUN useradd --create-home --uid 10001 app \
    && mkdir -p /app/media /app/staticfiles /app/huey-data /app/.cache/matplotlib \
    && chmod +x /usr/local/bin/entrypoint.sh \
    && chown -R app:app /app /home/app

# No se corre como root: el contenedor monta el checkout y escribe en el.
USER app

EXPOSE 8000

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]

# `compose` sobrescribe este comando con el juego completo de flags; esto es lo
# que corre un `docker run` suelto. El control socket va con ruta explicita: sin
# ella Gunicorn lo intenta en `$HOME/.gunicorn/` y el contenedor, que corre con el
# uid del host y sin HOME, no puede crearlo.
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--control-socket", "/tmp/gunicorn.ctl"]
