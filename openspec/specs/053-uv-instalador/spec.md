# 053-uv-instalador — requisitos

## S1 — El venv del servidor deja de derivar

Después de cada deploy, el `.venv` de la aplicación DEBE contener exactamente
los paquetes que declara `requirements/prod.txt` y sus dependencias transitivas.
Un paquete que salió de `requirements/` NO DEBE seguir instalado después del
deploy siguiente.

## S2 — `uv` vive fuera del venv que se poda

`uv` DEBE instalarse en un directorio propio (`/opt/webcmp-uv`) con una versión
fijada, y NO DEBE depender del venv de la aplicación. Instalarlo DEBE ser
idempotente: una segunda corrida de `install.sh` no lo reinstala si ya responde
`--version` con la versión fijada.

- El binario DEBE funcionar sin `PATH` especial ni `home` del operador.

## S3 — Caché escribible sin `home`

La instalación DEBE usar un `UV_CACHE_DIR` escribible por el usuario de
servicio, creado por el instalador con el mismo criterio que `PIP_CACHE_DIR`.
Sin él, cada deploy vuelve a descargar todo y un corte de red lo tumba.

## S4 — Un solo comando para los tres puntos

`install.sh` (paso 25), `deploy.sh` (paso 2) y `deploy.sh` (`rollback()`) DEBEN
instalar con `uv pip install --exact --python <venv> -r requirements/prod.txt`.
El comando y la ruta del binario DEBEN coincidir en los tres: un rollback que
instala distinto NO restaura el set anterior.

## S5 — Compatibilidad comprobada después de instalar

Después de instalar, la instalación DEBE correr `uv pip check` contra el venv
objetivo. En `install.sh` y en el deploy es fatal; en el rollback NO DEBE abortar
la vuelta atrás: solo avisa.

- `requirements/prod.txt` NO DEBE necesitar `setuptools`, `wheel` ni
  `pkg_resources` en runtime. La comprobación es un venv limpio instalado con
  `--exact`, imports de las dependencias críticas y `manage.py check` en verde.

## S6 — La configuración no ofrece una herramienta que no existe

`deploy.env.example` y el `deploy.env` que escribe `install.sh` NO DEBEN ofrecer
`PIP` ni `PIP_CACHE_DIR`. DEBEN documentar `UV` y `UV_CACHE_DIR`, con sus
defaults, como escape para una ruta distinta.

## S7 — El rollback no se degrada

`rollback()` DEBE seguir sin abortar por fallas de instalación o de diagnóstico:
un `|| warn` DEBE cubrir tanto la instalación como `uv pip check`. Un rollback
que muere a mitad deja el servidor en el estado que intentaba evitar.

## S8 — Tests que fijan el comportamiento

`deploy/tests/` DEBE tener un test que falle si `--exact` desaparece de
cualquiera de los tres puntos o si deploy y rollback dejan de usar la misma
herramienta. `make test-deploy` DEBE quedar en verde.

## S9 — Documentación alineada

`deploy/README-deploy.md` DEBE nombrar el comando real en la tabla de pasos, en
la instalación manual y en la nota de caché. NO DEBE quedar ninguna instrucción
que mande a invocar `pip install` para producción ni a usar `.venv/bin/pip`.
