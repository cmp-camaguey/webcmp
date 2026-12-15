# 053 — Diseño

## Por qué `--exact` y no `uv pip sync`

`uv pip sync` asume un archivo **compilado**: la salida de `pip compile` o `uv
export`, con **todo** el árbol transitivo. Si falta una dependencia transitiva,
no la instala. Los `requirements/` de este proyecto son lo contrario:
dependencias directas pinadas a mano, con `-r base.txt`.

Adoptar `sync` obligaba a mantener un lockfile generado, y eso choca con
Dependabot: cada PR que actualice `base.txt` dejaría el lock viejo, y el fallo
aparecería como un paquete faltante en producción.

`uv pip install --exact` resuelve dependencias desde el archivo suelto y elimina
lo que sobra. Es el comportamiento que hace falta.

## Qué conserva y qué borra `--exact` (verificado, no supuesto)

Prueba sobre un venv temporal con `uv 0.13.15`:

| Paquete | Resultado |
| --- | --- |
| `sortedcontainers` (huérfano) | eliminado |
| `setuptools` | eliminado |
| `wheel` | eliminado |
| `packaging` | eliminado |
| `pip` | **conservado** |

`uv` trata `pip` como paquete semilla y no lo elimina. Consecuencias:

- El shim `$VENV/bin/pip` sobrevive, así que nada que invoque pip queda roto por
  sorpresa. Aun así, los tres puntos usan `uv`: la resolución de uv no es
  idéntica a la de pip, y el rollback tiene que reconstruir el mismo set.
- `setuptools` sí desaparece. En `requirements/prod.txt` no está listado y el
  código no importa `pkg_resources` ni `setuptools`; `dev.txt` los lista a
  propósito para tooling de desarrollo. Queda cubierto por la verificación de
  imports y `manage.py check` sobre un venv instalado con `--exact`.

## Dónde vive `uv`

Un venv dedicado, `/opt/webcmp-uv`, con `uv==0.13.15` instalado por pip desde
PyPI. El binario queda en `/opt/webcmp-uv/bin/uv`.

Por qué no otras opciones:

- **En el venv de la aplicación**: `--exact` lo borraría en la primera corrida.
- **Binario del sistema desde el tarball de GitHub**: es un mecanismo de
  descarga que el repo no tiene, añade detección de arquitectura y checksum, y
  depende de un host que en este servidor no es el que ya funciona.
- **`apt`**: `uv` no está en los repositorios de la distribución.

El venv dedicado usa el mismo canal (PyPI, con el mirror que el servidor ya
tiene configurado) y el mismo `PIP_CACHE_DIR`. Cuesta ~52 MB en disco.

El binario se comprobó funcionando con `env -i` (sin `PATH`), así que no depende
del entorno del operador.

## Variables

| Variable | Default | Rol |
| --- | --- | --- |
| `UV` | `/opt/webcmp-uv/bin/uv` | Binario. Escape para una ruta distinta, igual que hoy `PIP` |
| `UV_CACHE_DIR` | `/var/cache/webcmp-uv` | Caché de ruedas. La cuenta de servicio no tiene `home` |
| `UV_PYTHON` | `$APP_DIR/.venv/bin/python` | Intérprete objetivo, siempre por `--python` explícito |

`PIP` y `PIP_CACHE_DIR` salen de `deploy.env.example` y del escritor de
`install.sh`: con `uv` en los tres puntos no quedan usos, y el example hoy
ofrece `PIP=/srv/webcmp/.venv/bin/pip`, que contradice al propio `install.sh`
—que deliberadamente no lo escribe—. Se deja `PIP_CACHE_DIR` en `install.sh`
solo si el pip del venv dedicado lo usa para instalar uv; se documenta así.

## Comando único

```bash
sudo -u "$DEPLOY_USER" env "UV_CACHE_DIR=$UV_CACHE_DIR" \
    "$UV" pip install --exact --python "$UV_PYTHON" -r "$APP_DIR/requirements/prod.txt"
```

`env UV_CACHE_DIR=...` no es cosmético: `sudo` aplica `env_reset` y descarta el
entorno del llamador, así que un `export` del script no llega al comando. Es el
mismo motivo que ya documenta el bloque de pip.

Después de instalar, `uv pip check --python "$UV_PYTHON"`: en el deploy es
fatal, en el rollback solo avisa (el rollback no debe abortar por diagnóstico).

## Riesgo y red de seguridad

El cambio toca el instalador y el deploy (item 5: installers/deploy). La red de
seguridad ya existe: si el venv queda incompatible, el health check del deploy
falla y dispara el rollback, que reconstruye el set del commit anterior con la
misma herramienta.

## Orden de los pasos

En `install.sh`, el venv de herramientas se crea **antes** del paso 25 y
**después** de los paquetes de sistema (necesita `python3-venv`, que ya está en
`APT_PACKAGES`). Es idempotente: si el binario existe y responde `--version`, no
se reinstala.
