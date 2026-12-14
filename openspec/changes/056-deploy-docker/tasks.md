# 056 — Tareas

## 1. Ejecutor en `deploy/docker/`

- [x] 1.1 `webcmp-deploy-docker.sh`: lock, árbol limpio, fases `code`, `deps`,
  `checks`, `backup`, `apply`, `restart`, `healthcheck`, `rollback` y escritura
  atómica de `DEPLOYED_FILE` (S4, S5, S6)
- [x] 1.2 `webcmp-autodeploy-docker.sh`: consume `deploy-request` antes del lock,
  resuelve destino con `git ls-remote`, valida 40 hex, escribe `running`/`ok`/
  `failed` y rota el log a 512 KB (S2, S4)
- [x] 1.3 `deploy-docker.env.example` con las nueve variables y sus defaults (S7)
- [x] 1.4 `units/webcmp-docker-autodeploy.path` y `.service`, con
  `PathExists=/var/lib/webcmp/deploy-request`, `User=root`,
  `TimeoutStartSec=45min` (S3, S8)
- [x] 1.5 `install-docker-units.sh`: instala scripts en `/usr/local/sbin`,
  unidades en `/etc/systemd/system`, entorno si no existe, `daemon-reload` y
  `enable --now` del `.path` (S8)

## 2. Arnés del modo contenedor

- [x] 2.1 `deploy/tests-docker/run.sh` + `lib.sh` con stubs de `docker`, `git` y
  `curl`, siguiendo el estilo de `deploy/tests/lib.sh` (S1, S8)
- [x] 2.2 Test: árbol sucio → falla sin tocar nada (S4)
- [x] 2.3 Test: lock tomado → sale 0 sin desplegar (S4)
- [x] 2.4 Test: destino inválido o `expected_sha` distinto → usa el del
  `ls-remote` (S4)
- [x] 2.5 Test: éxito → fases en orden, `deployed` con el SHA, estado `ok` (S2)
- [x] 2.6 Test: fallo en `healthcheck` → rollback a `previous_sha` y estado
  `failed` (S5)
- [x] 2.7 Test: migraciones pendientes sin respaldo → aborta antes de `apply`
  (S6)

## 3. Verificación en el lab

- [ ] 3.1 Instalar las unidades en el host y comprobar `systemctl is-active`
- [ ] 3.2 Pedir la actualización desde el panel y ver el estado/progreso/log
- [ ] 3.3 Comprobar que el SHA desplegado cambió y que el sitio responde
- [x] 3.4 Confirmar que ningún archivo del modo systemd cambió (`git diff dev --
  deploy/ ':!deploy/docker' ':!deploy/tests-docker'`)

## 4. Documentación

- [x] 4.1 `docs/5-deploy-docker.md`: requisitos, instalación del ejecutor,
  contrato de archivos y rollback
- [x] 4.2 `deploy/README-deploy.md`: línea sobre el otro camino sin reescribirlo

## Log

- **L1.** Pedido textual: «en el docker que esta actual el boton actualizar me dice
  que git no esta instalado en este servidor por ende el actualizar no funciona,
  se puede hacer funcionar?» y «ok entonces el actualizar de verdad en docker si
  tenemos que hacerlo».
- **L2.** Aclaración textual: «solo lo remplaza en el modo contenedor el de
  produccion se queda como esta».
- **L3.** Mapa medido del modo systemd (`deploy/autodeploy.sh`,
  `deploy/deploy.sh`, unidades e instaladores): contrato de archivos completo y
  fases del despliegue, usado como base del diseño D2 y D4.
- **L4.** Tareas 1 y 2 implementadas en `deploy/docker/` y `deploy/tests-docker/`.
  `bash deploy/tests-docker/run.sh`: **72 ok, 0 falla(s)**, `rc=0`. `bash -n` en
  los 12 scripts: 12/12 ok.
- **L5.** Hueco encontrado en la verificacion en el lab: `/var/lib/webcmp` no
  existia en el host y el contenedor no lo tenia montado, asi que la peticion se
  escribia en la capa del contenedor y el `.path` del host nunca la veia. Se
  agrego el bind en `docker-compose.yml` (`/var/lib/webcmp` y `/etc/webcmp:ro`).
- **L6.** Modo 2775 de `STATE_DIR` deja escribir al dueno y al GRUPO, no a
  «otros»: con `root:root` y un contenedor `1000:1000` el panel no podia crear la
  peticion. El instalador ahora usa `STATE_GID` (default: el gid de quien invoca
  sudo, que es el mismo `HOST_GID` del compose) y compara permisos por numero.
  `DRY_RUN=1` verificado sin root: `install -d -o 0 -g 1000 -m 2775 /var/lib/webcmp`.
- **L7.** `HEALTHCHECK_INSECURE` se agrego porque el lab sirve un certificado
  autofirmado: con verificacion TLS el health check fallaba y el despliegue se
  revertia solo por eso.
- **L8.** El boton en el lab ya resuelve la version: `git version 2.39.5` dentro
  del contenedor y `build_state()` devuelve `latest=339215a8`, 38 tags, sin error.
  Antes de eso respondia «git no esta instalado en el servidor», que es lo que
  reporto el operador.
- **L9.** Pendiente de verificacion en el host: 3.1 a 3.3 necesitan `sudo`, y
  esta sesion no tiene sudo sin contrasena. La instalacion la corre el operador.
