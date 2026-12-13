# 053 — Tareas

## 1. Herramienta

- [x] 1.1 `install.sh`: venv dedicado `/opt/webcmp-uv` con `uv==0.13.15`
  instalado por pip, idempotente, después de los paquetes de sistema (S1, S2)
- [x] 1.2 `UV_CACHE_DIR` con default `/var/cache/webcmp-uv`, creado y cedido al
  usuario de servicio como ya se hace con `PIP_CACHE_DIR` (S3)

## 2. Instalación

- [x] 2.1 `install.sh` paso 25: `uv pip install --exact` + `uv pip check` (S4, S5)
- [x] 2.2 `deploy.sh` paso 2: mismo comando que `install.sh` (S4, S6)

## 3. Rollback

- [x] 3.1 `deploy.sh` `rollback()`: mismo comando, con `uv pip check` no fatal
  (S6, S7)
- [x] 3.2 `PIP`/`PIP_CACHE_DIR` fuera de `deploy.env.example` y del escritor de
  `deploy.env`; se documenta `UV`/`UV_CACHE_DIR` (S8)

## 4. Verificación y documentación

- [x] 4.1 Test en `deploy/tests/` que fije `--exact` en los tres puntos y la
  simetría deploy/rollback (S6, S9)
- [x] 4.2 `deploy/README-deploy.md`: tabla de pasos, ruta manual y nota de caché
  (S10)
- [x] 4.3 Prueba real: venv limpio con `--exact` desde `requirements/prod.txt`,
  `manage.py check` en verde y `uv pip check` compatible (S5)

## Log

- **L1.** Pedido: «perfeco y lo de uv se hizo o esta pendiente, dame una lista de
  lo que queda por hacer» y después «perfecto ayudame tu a decidir que es lo
  mejor» → «si dale».
- **L2.** Decisión: `uv pip install --exact`, no `uv pip sync`. `sync` exige un
  archivo compilado con todo el árbol transitivo y no instala lo que falte; los
  requirements de este proyecto son directas pinadas a mano, y un lockfile
  chocaría con Dependabot.
- **L3.** Decisión: `uv` en un venv dedicado `/opt/webcmp-uv`, no en el venv de la
  aplicación (la poda lo borraría) ni como tarball de GitHub (mecanismo nuevo y
  host distinto al que ya funciona en el servidor).
- **L4.** Verificación propia que corrige el diseño inicial: `--exact` **conserva
  `pip`** y elimina `setuptools`, `wheel`, `packaging` y los huérfanos. El
  argumento de que la poda rompería el rollback por borrar pip era falso; el
  rollback igual usa uv, por consistencia de resolución y para reconstruir el set
  exacto.
- **L5.** Contradicción encontrada: `deploy.env.example` ofrece
  `PIP=/srv/webcmp/.venv/bin/pip` mientras `install.sh` explica que no escribe
  `PIP` porque ese shim no existe en un venv de uv. El cambio retira `PIP` de los
  dos lados.

- **L6.** Prueba real (4.3) sobre un venv limpio con `uv 0.13.15`:
  `uv pip install --exact -r requirements/prod.txt` instaló los 54 paquetes,
  `import django/rest_framework/huey/psycopg/PIL` y `weasyprint` cargaron,
  `uv pip check` reportó todos compatibles y `manage.py check` con `PRODUCTION=1`
  salió sin issues. El binario funciona con `env -i`, sin `PATH`.
- **L7.** Hallazgo fuera de alcance: en `dev`, `deploy/tests/run.sh` imprime 16
  líneas `FALLA` de los bloques de `restore`/`backup` y aun así resume "0 falla(s)".
  Esos asserts corren en un subshell y su contador no llega al resumen, así que
  dieciséis comprobaciones fallan en silencio. Se confirma sobre `dev` sin este
  cambio. No se arregla aca: va como cambio aparte del arnés.
