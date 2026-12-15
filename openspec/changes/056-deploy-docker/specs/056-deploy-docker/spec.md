# 056 — Requisitos

## S1 — El modo systemd no cambia

Ningún archivo fuera de `deploy/docker/` y `deploy/tests-docker/` cambia de
comportamiento: `deploy/deploy.sh`, `deploy/autodeploy.sh`, `deploy/apply-env.sh`,
`deploy/install*.sh` y `deploy/systemd/*` quedan igual. El ejecutor Docker es un
camino paralelo que solo se instala en modo contenedor.

## S2 — El botón «Actualizar» funciona en modo contenedor

Con la unidad instalada y una versión nueva en la rama desplegada, pulsar
«Actualizar» en el panel DEBE dejar el sitio sirviendo el commit nuevo sin
intervención por SSH. El panel DEBE mostrar estado, progreso y log del intento
leyendo los mismos archivos que en systemd.

## S3 — El contenedor no obtiene privilegios

El servicio `web` NO DEBE montar `/var/run/docker.sock` ni correr como root. La
petición se escribe desde el proceso web sin privilegios y la ejecuta una unidad
del host.

## S4 — Precondiciones del despliegue

El ejecutor DEBE tomar un lock exclusivo, DEBE negarse a desplegar con el árbol
de trabajo sucio, DEBE resolver el destino con `git ls-remote` validando
`^[0-9a-f]{40}$` y NO DEBE confiar en el `expected_sha` de la petición.

## S5 — Rollback ante fallo

Si falla el build, los checks, la aplicación de migraciones o el healthcheck
después de cambiar de commit, el ejecutor DEBE volver al commit anterior,
reconstruir y dejarlo sirviendo, y DEBE registrar el paso `rollback` y el estado
`failed`. NO DEBE revertir migraciones y DEBE advertirlo nombrando el respaldo.

## S6 — Respaldo antes de migrar

Si hay migraciones pendientes, el ejecutor DEBE hacer un `pg_dump` del servicio
de base de datos en `DB_BACKUP_DIR` antes de aplicarlas y DEBE abortar si el
respaldo falla.

## S7 — Configuración por archivo de entorno

El ejecutor DEBE leer el archivo indicado por `CONFIG`, que la unidad DEBE pasar
con `Environment=CONFIG=`, con defaults para `APP_DIR`, `REPO_URL`, `BRANCH_REF`,
`COMPOSE_ARGS`, `PROJECT`, `HEALTHCHECK_URL`, `HEALTHCHECK_INSECURE`,
`STATE_DIR` y `DB_BACKUP_DIR`. Un valor ausente NO DEBE romper el arranque.

La instalación DEBE quedar bajo el HOME del operador: `STATE_DIR` en
`~/.local/state/webcmp`, la configuración en `~/.config/webcmp/deploy-docker.env`
(0600) y el SHA desplegado en `$STATE_DIR/deployed`.

## S8 — Instalación acotada al modo contenedor

`deploy/docker/install-docker-units.sh` DEBE ser no interactivo e idempotente,
DEBE instalar los scripts fuera del checkout, las unidades de **usuario** en
`~/.config/systemd/user`, el archivo de entorno si no existe, y DEBE habilitar el
`.path`. NO DEBE tocar unidades del modo systemd.

## S9 — Sin privilegios para instalar ni operar

El instalador NO DEBE requerir root: `DRY_RUN=1` DEBE funcionar sin privilegios y
la instalación completa DEBE correr como el usuario que opera `docker`. Las
unidades DEBEN ser de `systemd --user`, sin `User=`, sin
`network-online.target` y con `WantedBy=default.target`. Para operar sin sesión
abierta, la vía documentada DEBE ser `loginctl enable-linger`.
