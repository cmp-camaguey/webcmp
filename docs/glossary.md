---
title: Glossary — Centro Meteorológico Provincial Camagüey
owner: TBD
sources:
  - AGENTS.md
  - apps/meteo/models.py
  - apps/commercial/models.py
  - config/huey.py
verified: 7d34c59a
status: current
---

# Glossary — Centro Meteorológico Provincial Camagüey

This glossary defines the terms used across the project documentation. Each term links to the document where it is first defined; other docs link to it instead of repeating the definition.

| Term | Definition | First defined in |
|---|---|---|
| **OpenSpec** | Sistema de propuesta y seguimiento de features en `openspec/changes/`. Un feature vive en `openspec/changes/NNN-nombre/`: proposal.md → design.md → specs/NNN-nombre/spec.md → implementación → promoción a openspec/specs/. | `references/architecture-docs.md` |
| **ODD** | Organic Driven Development: el flujo de trabajo definido para este orquestador. Cada petición entra sin preguntar y se aplican los pasos: autorizar, explorar, resolver incertidumbre, clasificar, rastrear, implementar, cerrar. | `AGENTS.md` |
| **deploy-request** | Archivo creado por la UI para solicitar una actualización del despliegue. Una unidad `.path` del host la recoge y ejecuta el ejecutor correspondiente (systemd o Docker). | `docs/operations/deploy-and-rollback.md` |
| **STATE_DIR** | Directorio donde se escriben los archivos de estado del despliegue (`deploy-status.json`, `deploy-progress.json`, `deploy.log`, `deployed`). Compartido entre host y contenedor mediante bind mount. | `docs/architecture/deployment.md` |
| **DEPLOYED_FILE** | Archivo que contiene el SHA (40 hex) del commit que quedó sirviendo después de un despliegue exitoso. Vive en `STATE_DIR`. | `docs/architecture/deployment.md` |
| **FileHandlerMixin** | Mixin obligatorio en cualquier modelo con `FileField`/`ImageField`. Se encarga de la gestión de archivos (subida, eliminación, rutas). | `AGENTS.md` |
| **Soft delete** | Patrón de eliminación lógica: los modelos de negocio sensibles usan `record_active=True` para filtrar registros. El manager por defecto no lo excluye automáticamente. | `AGENTS.md` |
| **UUID en URL** | Las URLs de modelos expuestos usan `uuid` en lugar de `pk`. Ejemplo: `/api/stations/<uuid:uuid>/`. | `AGENTS.md` |
| **DataTables** | Componente jQuery que paginación y filtrado realizan en el cliente. Las vistas que las usan no llevan `paginate_by`. | `AGENTS.md` |
| **Tabler** | Tema Bootstrap 5 usado en todas las vistas UI. | `AGENTS.md` |
| **CheckUserProfileMiddleware** | Middleware que verifica que el usuario tenga un perfil creado antes de permitir el acceso. | `AGENTS.md` |
| **MaintenanceModeMiddleware** | Middleware que pone el sitio en modo mantenimiento. Pasa por `/login/` y `/logout/` para que un usuario con sesión abierta pueda cerrarla. | `AGENTS.md` |
| **LDAP3Backend** | Backend de autenticación LDAP opcional. Si falla o no está configurado, se usa `ModelBackend` como fallback. | `AGENTS.md` |
| **Profile** | Modelo vinculado a `User` por señal `post_save`. Almacena configuraciones por usuario (newsletter, etc.). | `AGENTS.md` |
| **CompanySettings** | Singleton (`pk=1`) con datos fiscales de la empresa. | `AGENTS.md` |
| **SiteConfiguration** | Modelo con flag `maintenance_mode`. | `AGENTS.md` |
| **Forecast** | Predicción meteorológica: 3 regiones (north/interior/south) × 3 períodos (mañana/tarde/noche) + 5 días extendido + datos astronómicos. | `apps/meteo/models.py` |
| **Warning** | Aviso unificado con `warning_type` (early/tropical_cyclone/storm). Tiene `uuid`, `summary`, `file` (PDF), `valid_until`, `email_recipient_list`. Se borra físicamente con permiso `delete_warning`. | `apps/meteo/models.py` |
| **WeatherReport** | Reporte por tipo (today/tomorrow/commentary/note) con PDF y lista de correo. | `apps/meteo/models.py` |
| **Province / Town / Station** | Geografía del sistema: Province (provincia), Town (municipio), Station (estación meteorológica). | `apps/meteo/models.py` |
| **Customer** | Datos fiscales cubanos (REEUP, NIT, cuenta bancaria). `client_type` (natural/jurídica). | `apps/commercial/models.py` |
| **Service** | Servicio público o comercial con precio (CUP), código, PDF e imagen. | `apps/commercial/models.py` |
| **ServiceSubscription** | Suscripción de servicio con soft delete (`record_active`). Estados: requested → pending → paid → expired. | `apps/commercial/models.py` |
| **Invoice / InvoiceItem** | Facturación con cálculo automático de importe. InvoiceItem no tiene soft delete forzado. | `apps/commercial/models.py` |
| **Contract / Certificate** | Servicios comerciales con PDF asociado. | `apps/commercial/models.py` |
| **Huey** | Biblioteca de colas para Python. El proyecto usa Huey para tareas en segundo plano (envios de correo, generación de PDFs). | `config/huey.py` |
| **OpenAPI / DRF schema** | Esquema de la API REST generado por `drf-spectacular` en `/api/schema/`. | `apps/api/views.py` |

## Open questions (TBD)

| Question | Owner | Status |
|---|---|---|
| SLOs y objetivos de latency para los endpoints de la API | `api-team` | `TBD` |
| Política de retención de logs de despliegue | `ops-team` | `TBD` |
| Clasificación de datos de clientes (GDPR, LOPD) | `legal-team` | `TBD` |
| Estrategia de backup de base de datos PostgreSQL | `ops-team` | `TBD` |
