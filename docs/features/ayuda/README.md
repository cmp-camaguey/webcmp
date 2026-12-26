---
title: Feature: Ayuda — Centro Meteorológico Provincial Camagüey
owner: TBD
sources:
  - apps/ayuda/**
  - apps/commercial/scope.py
  - apps/user_auth/roles.py
  - apps/user_auth/scopes.py
  - templates/includes/dashboard/menu/_ayuda.html
verified: 06153b6e
status: current
---

# Feature: Ayuda — Centro Meteorológico Provincial Camagüey

## What it does

La app `ayuda` publica la ayuda del sitio separada por audiencia y rol. No tiene
modelos ni lógica de negocio: son vistas `TemplateView` con plantillas Tabler. Los
layouts `home.html` y `dashboard.html` ya envuelven el contenido en `.container-xl`;
las plantillas de ayuda no abren otro contenedor.

### Ayuda pública (visitantes y clientes)

Accesible sin sesión, bajo `layouts/home.html`:

- **Ayuda** (`/ayuda/`): punto de entrada con tarjetas para visitantes y clientes.
- **Comenzando** (`/ayuda/comenzando/`): crear cuenta, iniciar sesión y configurar el perfil.
- **Portal público** (`/ayuda/portal/`): pronósticos, avisos meteorológicos y boletines.
- **Servicios comerciales** (`/ayuda/servicios/`): catálogo, suscripciones, facturas y certificados.
- **Guía del cliente** (`/ayuda/cliente/`): gestionar cuenta, suscripciones, facturas,
  certificados y solicitudes desde el portal.
- **Preguntas frecuentes** (`/ayuda/preguntas/`): FAQ para visitantes y clientes.

El contexto público expone `viewer_role` (`visitante` o `cliente`) y
`viewer_is_client` usando `apps.commercial.scope.is_client`; el visitante y el cliente
ven avisos y accesos distintos en las páginas de ayuda.

### Ayuda del panel administrativo (trabajadores)

Usa `layouts/dashboard.html` y exige una sesión de staff: un anónimo redirige al login
y un usuario autenticado sin `is_staff` recibe `403`.

- **Panel administrativo** (`/ayuda/panel/`): muestra el alcance real del usuario
  (grupos de módulo y roles de estación) y las tarjetas a las guías de área que puede
  abrir.
- **Guías por área** (`/ayuda/panel/<rol>/`): `meteorologia`, `comercial`,
  `publicaciones`, `legal`, `configuracion`, `usuarios` y `sistema`. Cada una exige
  staff más acceso al área; un rol desconocido responde `404`.
- Los roles, permisos y niveles se resuelven en `apps/ayuda/roles.py`:
  `staff_gate`, `has_role`, `role_level`, `role_cards`, `access_summary` y
  `viewer_role`. `has_role` concede acceso al superusuario, a quien tiene permisos del
  área (`ROLE_PERMISSIONS`), a quien tiene rol de estación para `meteorologia` y a
  `scopes.is_user_viewer` para `usuarios`.
- `role_level` muestra el nivel guardado del módulo (`Ver`, `Editar` o `Gestionar`),
  o `Rol de estación` / `Permiso directo` cuando no hay grupo de módulo; el
  superusuario ve `Acceso total`.

### Menús

- El menú público enlaza `ayuda:index`.
- El menú del dashboard (`templates/includes/dashboard/menu/_ayuda.html`) enlaza
  `ayuda:panel` para staff, `ayuda:cliente` para clientes (`is_client`) y
  `ayuda:index` para el resto.

## Who uses it

- **Visitantes**: consultan la ayuda pública desde el portal o `/ayuda/`.
- **Clientes**: usan la guía del cliente; el menú del dashboard les enlaza `ayuda:cliente`.
- **Trabajadores del CMP (staff)**: entran a la ayuda del panel y a la guía de su área
  desde el menú `Ayuda` del dashboard.

## Routes and access

| Ruta | Name | Acceso |
|---|---|---|
| `/ayuda/` | `ayuda:index` | Público |
| `/ayuda/comenzando/` | `ayuda:comenzando` | Público |
| `/ayuda/portal/` | `ayuda:portal` | Público |
| `/ayuda/servicios/` | `ayuda:servicios` | Público |
| `/ayuda/cliente/` | `ayuda:cliente` | Público |
| `/ayuda/preguntas/` | `ayuda:preguntas` | Público |
| `/ayuda/panel/` | `ayuda:panel` | Staff |
| `/ayuda/panel/<slug:role>/` | `ayuda:panel_rol` | Staff con acceso al área; superusuario siempre |

## Components (C4 level 3)

```mermaid
flowchart TB
    subgraph publico["Ayuda pública (home.html)"]
        index["Ayuda<br/>/ayuda/"]
        comenzando["Comenzando"]
        portal["Portal público"]
        servicios["Servicios comerciales"]
        cliente["Guía del cliente"]
        preguntas["Preguntas frecuentes"]
    end

    subgraph staff["Ayuda del panel (dashboard.html, staff)"]
        panel["Panel administrativo<br/>/ayuda/panel/"]
        rol["Guía por área<br/>/ayuda/panel/&lt;rol&gt;/"]
    end

    roles["roles.py<br/>has_role / role_level"]

    menu_home["Menú público<br/>home/menu-list.html"] --> index
    menu_dash["Menú del dashboard<br/>dashboard/menu/_ayuda.html"] -->|"staff"| panel
    menu_dash -->|"cliente"| cliente
    menu_dash -->|"resto"| index
    index --> comenzando
    index --> portal
    index --> servicios
    index --> cliente
    index --> preguntas
    panel --> roles
    roles -->|"área permitida"| rol
```

| Componente | Responsabilidad | Código |
|---|---|---|
| `AyudaPublicMixin` | Contexto público: `parent='ayuda'`, `segment`, `viewer_role`, `viewer_is_client` | `apps/ayuda/views.py` |
| `AyudaIndexView` | Ayuda pública (`title='Ayuda'`, `segment='ayuda'`; layout `home.html`) | `apps/ayuda/views.py` |
| `AyudaComenzandoView` | Primeros pasos | `apps/ayuda/views.py` |
| `AyudaPortalView` | Portal público y lectura de pronósticos/avisos | `apps/ayuda/views.py` |
| `AyudaServiciosView` | Servicios comerciales | `apps/ayuda/views.py` |
| `AyudaClienteView` | Guía pública del cliente (`ayuda:cliente`) | `apps/ayuda/views.py` |
| `AyudaPreguntasView` | Preguntas frecuentes | `apps/ayuda/views.py` |
| `AyudaPanelView` | Resumen del panel: `role_cards`, `access_summary`; guard de staff | `apps/ayuda/views.py` |
| `AyudaPanelRolView` | Guía de un área (`panel_<rol>.html`); `404` si el rol no existe; guard staff + `has_role` | `apps/ayuda/views.py` |
| `roles.py` | Resolución central de roles, permisos y niveles de la ayuda | `apps/ayuda/roles.py` |
| Plantillas y navegación | `pages/ayuda/*.html`, `_public_nav.html`, `_panel_nav.html` | `apps/ayuda/templates/pages/ayuda/` |
| URLs de `ayuda` | `app_name='ayuda'`; names públicos, `panel` y `panel_rol`; montadas en `/ayuda/` | `apps/ayuda/urls.py`, `config/urls.py` |

## Depends on / used by

- **Depende de**: `templates/layouts/home.html` (páginas públicas) y
  `templates/layouts/dashboard.html` (ayuda del panel); `django.contrib.auth.mixins`
  para los guards; `apps.commercial.scope.is_client` para distinguir cliente de
  visitante; `apps.user_auth.scopes` y `apps.user_auth.roles` para permisos de módulo,
  estación y alcance de usuarios.
- **Usada por**: el menú público (`templates/includes/home/menu-list.html`, siempre
  `ayuda:index`) y el menú del dashboard
  (`templates/includes/dashboard/menu/_ayuda.html`, incluido desde
  `templates/includes/dashboard/menu-list.html`).
- Registrada en `config/settings/base.py` (`INSTALLED_APPS`, `apps.ayuda.apps.AyudaConfig`).

## Notes

- Sin modelos de datos: no aplica `data.md` ni `states.md`.
- Sin flujos de estado ni transacciones: no aplica `flows.md`.
- Las guías de área enlazan las rutas reales de cada módulo y ocultan las acciones de
  creación/edición cuando el usuario no tiene el permiso o el alcance correspondiente.
- `apps/ayuda/tests/test_views.py` cubre las páginas públicas (incluida la guía del
  cliente y la variante visitante/cliente), la ausencia de contenedores duplicados, el
  acceso al panel y a cada guía de área (anónimo, cliente, staff sin permisos, staff
  con grupo de módulo, permiso directo, rol de estación, superusuario y rol
  desconocido), los botones condicionados por permiso y los enlaces de los menús.
