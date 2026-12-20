---
title: Non-Functional Requirements — Centro Meteorológico Provincial Camagüey
owner: TBD
sources:
  - config/settings/base.py
  - config/settings/production.py
  - docker-compose.yml
  - deploy/docker/webcmp-deploy-docker.sh
  - apps/commercial/models.py
  - AGENTS.md
verified: 7d34c59a
status: current
---

# Non-Functional Requirements — Centro Meteorológico Provincial Camagüey

Requisitos no funcionales del sistema, grounded en la configuración y el código existente.

| Categoría | Requisito | Origen en el código | Comentario |
|---|---|---|---|
| **Performance** | Time-to-first-byte < 2 s para páginas públicas | `config/settings/production.py` | `DEBUG = False`, `ALLOWED_HOSTS` configurado |
| **Performance** | API response < 500 ms (p95) | `apps/api/views.py` | Usa `DjangoModelPermissionsOrAnonReadOnly` |
| **Security** | Rate limit 100/h anónimo, 1000/h autenticado | `config/settings/base.py` | Configurado en DRF `DEFAULT_THROTTLE_RATES` |
| **Security** | HTTPS obligatorio en producción | `config/settings/production.py` | `SECURE_SSL_REDIRECT = True` |
| **Security** | Certificados autofirmados en Docker lab | `docker-compose.yml` | `HEALTHCHECK_INSECURE` flag para health check |
| **Reliability** | Base de datos PostgreSQL con healthcheck cada 5 s | `docker-compose.yml` | `pg_isready` en el contenedor `db` |
| **Reliability** | Gunicorn control socket con modo 0600 | `docker-compose.yml` | `--control-socket-mode "0600"` |
| **Deploy** | Botón "Actualizar" responde en < 5 min | `deploy/docker/webcmp-deploy-docker.sh` | Fases con timeouts individualizados |
| **Deploy** | Rollback en < 2 min si healthcheck falla | `deploy/docker/webcmp-deploy-docker.sh` | `trap` en EXIT + `previous_sha` |
| **Observability** | Logs de despliegue rotados a 512 KB | `deploy/docker/webcmp-deploy-docker.sh` | `rotated to 512 KB` |
| **Observability** | Estado, progreso y SHA desplegado en archivos compartidos | `deploy/docker/` | `deploy-status.json`, `deploy-progress.json`, `deployed` |
| **Multitenancy** | Modo multi-tenant con `ClientType natural/jurídica` | `apps/commercial/models.py` | `client_type` field |
| **Soft delete** | Modelos sensibles filtran `record_active=True` | `AGENTS.md` | Customer, Service, ServiceSubscription, Invoice, Contract, Certificate |
| **Internationalization** | `LANGUAGE_CODE = 'es-MX'`, `TIME_ZONE = 'America/Havana'` | `config/settings/base.py` | Idioma y zona horaria cubanos |
| **Static files** | WhiteNoise en producción, `static/` en dev | `AGENTS.md` | `STATICFILES_STORAGE` en producción |

## Open questions (TBD)

| Question | Owner | Status |
|---|---|---|
| Límite de tasa detallado por endpoint API | `api-team` | `TBD` |
| Política de retention de logs de despliegue (cuánto guardar) | `ops-team` | `TBD` |
| Umbrales de healthcheck personalizables por entorno | `devops-team` | `TBD` |
| Estrategia de migración cero-downtime | `dev-team` | `TBD` |
