# 055 — Portabilidad del entorno Docker

`make docker-up` funciona en cualquier máquina porque pasa `HOST_UID` y
`HOST_GID` reales. `docker compose` invocado a mano no los pasa: asume `1000` y,
en una máquina con otro uid, el contenedor no puede leer el checkout y Django
falla con `PermissionError` en medio de un traceback que no nombra la causa.
Crear el primer usuario del sitio dependía de esa diferencia.

Rama `fix/055-portabilidad-docker`, PR a `dev`.

## Motivación

El stack de `052` se armó para verse en cualquier PC, no solo en la del que lo
escribió. La documentación lo mostraba como si `docker compose exec web python
manage.py createsuperuser` fuera suficiente, y en una máquina con uid distinto de
`1000` ese comando es la primera cosa que se rompe.

El defecto es de diagnóstico, no de diseño: el compose ya corre con el uid del
host, pero el error aparecía lejos de su causa y sin decir qué hacer.

## Solución

- El entrypoint comprueba, antes de arrancar nada, que puede leer `/app`. Si no
  puede, dice con qué uid corre, a quién pertenece el checkout y cómo
  arrancarlo bien. Vive en la imagen, no en el checkout, así que corre incluso
  cuando `/app` no se puede leer.
- `make docker-superuser` como entrada soportada para crear el primer usuario.
- `docs/4-entorno-docker.md` reescrita para seguirla desde una máquina limpia:
  qué hace cada servicio, puesta en marcha paso a paso, comprobaciones de que
  quedó bien, ciclo de vida, permisos y problemas frecuentes.

## Criterios de aceptación

- Con un uid que no puede leer `/app`, el contenedor sale con código 1 y un
  mensaje que nombra los dos uid y el comando a correr.
- Con el uid correcto, `web` arranca, migra y responde.
- `make docker-superuser` crea un usuario y ese usuario entra por
  `/accounts/login/`.
- La guía permite levantar el stack en una máquina limpia sin consultar nada
  más.

## Fuera de alcance

- Producción: sigue en systemd y `deploy/` no cambia.
- No se agregan servicios ni se containeriza nada nuevo.
- No se monta el socket de Docker en ningún contenedor.
