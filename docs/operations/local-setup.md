---
title: Local Setup — Centro Meteorológico Provincial Camagüey
owner: TBD
sources:
  - docker-compose.yml
  - Makefile
  - AGENTS.md
  - config/settings/base.py
verified: 1fe89846
status: current
---

# Local Setup — Centro Meteorológico Provincial Camagüey

Instrucciones para levantar el entorno de desarrollo local. El sistema usa Docker Compose para el entorno aislado.

## Requisitos previos

| Requisito | Versión mínima | Comando de verificación |
|---|---|---|
| Docker | 20.10+`docker --version` | |
| Docker Compose | 2.20+`docker compose version` | |
| Python 3.14 | `python3 --version` | |
| Poetry o venv | `poetry --version` o `python3 -m venv --help` | |
| Node.js | No necesario (JS vendoreado) | — |
| PostgreSQL | Solo si no se usa Docker | `pg_isready` |

## Pasos para levantar el entorno

```bash
# 1. Clonar el repositorio
git clone https://github.com/cmp-camaguey/webcmp.git
cd webcmp

# 2. Crear y activar entorno virtual (opcional si se usa Docker)
python3 -m venv .venv
source .venv/bin/activate

# 3. Instalar dependencias
pip install -r requirements/base.txt
# Para desarrollo:
pip install -r requirements/dev.txt

# 4. Configurar entorno
cp .env.docker.example .env.docker
# Editar .env.docker con los valores locales (puertos, credenciales)

# 5. Levantar los contenedores
docker compose up -d --build

# 6. Esperar a que la base de datos esté lista
docker compose exec db wait-for-it db:5432 -- timeout=30

# 7. Ejecutar migraciones iniciales
docker compose exec web python manage.py makemigrations
docker compose exec web python manage.py migrate

# 8. Crear superusuario (desarrollo)
docker compose exec web python manage.py createsuperuser

# 9. Sembrar datos de desarrollo (estaciones, grupos, admin)
docker compose exec web RUN_DEV_SEED=1 python manage.py runserver

# 10. Verificar que todo funciona
#   - Portal público: http://localhost
#   - Panel administrativo: http://localhost/admin
#   - API schema: http://localhost/api/schema/
#   - RUM en http://localhost:8025 (Mailpit)
```

## Comandos útiles

| Comando | Descripción |
|---|---|
| `docker compose down` | Detener y remover contenedores |
| `docker compose restart` | Reiniciar todos los servicios |
| `docker compose logs -f web` | Ver logs en tiempo real del web |
| `docker compose exec web python manage.py test` | Ejecutar tests dentro del contenedor |
| `source .venv/bin/activate && python manage.py runserver` | Servidor local sin Docker (solo Python) |
| `make docker-up` | Atajo para `docker compose up -d --build` (ver Makefile) |

## Configuración después de levantar

1. **Acceder al panel**: `http://localhost/admin` con el superusuario creado
2. **Estaciones meteorológicas**: En el panel, añadir estaciones bajo `Stations`
3. **Predicciones**: Configurar `Forecasts` para las 3 regiones (north/interior/south)
4. **Avisos**: Crear `Warning` entries con `warning_type` (early/tropical_cyclone/storm)
5. **Servicios comerciales**: Dar de alta `Customer`, `Service`, `ServiceSubscription`, `Invoice`

## Sources

- `docker-compose.yml` — Definición completa del entorno
- `Makefile` — Atajos de makes (make docker-up, make test-deploy, etc.)
- `AGENTS.md` — Comandos y convenciones del proyecto
- `config/settings/base.py` — Configuración base del Django project
