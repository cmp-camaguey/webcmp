---
title: Feature: Ayuda — Centro Meteorológico Provincial Camagüey
owner: TBD
sources:
  - apps/ayuda/
verified: 8a4fed9a
status: current
---

# Feature: Ayuda — Centro Meteorológico Provincial Camagüey

## What it does

La app `ayuda` publica la guía de usuario del portal: páginas informativas sin lógica de negocio ni modelos propios. Incluye:

- **Guía de usuario** (`/ayuda/`): punto de entrada de la ayuda.
- **Comenzando** (`/ayuda/comenzando/`): primeros pasos en el portal.
- **Portal público** (`/ayuda/portal/`): cómo usar el portal meteorológico público.
- **Panel administrativo** (`/ayuda/panel/`): cómo usar el dashboard de administración.
- **Servicios comerciales** (`/ayuda/servicios/`): información de los servicios ofertados.
- **Preguntas frecuentes** (`/ayuda/preguntas/`): FAQ del portal.

## Who uses it

- **Usuarios del portal**: consultan la ayuda desde la navegación pública y el panel.
- **Administrativos**: consultan la ayuda del panel desde el menú de administración.

## Components (C4 level 3)

```mermaid
flowchart TB
    subgraph "UI Layer"
        urls["URLs<br/>`apps/ayuda/urls.py` (`app_name='ayuda'`)"]
        views["Vistas<br/>`apps/ayuda/views.py` (6 × TemplateView)"]
        templates["Templates<br/>`templates/pages/ayuda/*.html`"]
    end

    subgraph "Layout (shared)"
        base["Base layouts<br/>`templates/layouts/*.html`"]
        includes["Includes compartidos<br/>`templates/includes/`"]
    end

    urls -->|resuelve a| views
    views -->|renderizan| templates
    templates -->|extienden| base
    templates -->|usan| includes

    style views fill:#fff3e0,stroke:#f57c00,stroke-width:2px
```

| Componente | Responsabilidad | Código |
|---|---|---|
| `AyudaIndexView` | Guía de usuario (`title`, `segment=ayuda`) | `apps/ayuda/views.py` |
| `AyudaComenzandoView` | Primeros pasos (`segment=ayuda_comenzando`) | `apps/ayuda/views.py` |
| `AyudaPortalView` | Portal público (`segment=ayuda_portal`) | `apps/ayuda/views.py` |
| `AyudaPanelView` | Panel administrativo (`segment=ayuda_panel`) | `apps/ayuda/views.py` |
| `AyudaServiciosView` | Servicios comerciales (`segment=ayuda_servicios`) | `apps/ayuda/views.py` |
| `AyudaPreguntasView` | Preguntas frecuentes (`segment=ayuda_preguntas`) | `apps/ayuda/views.py` |
| URLs de `ayuda` | `app_name='ayuda'`, names `index`, `comenzando`, `portal`, `panel`, `servicios`, `preguntas` | `apps/ayuda/urls.py` |

## Depends on / used by

- **Depende de**: `apps.home` y los `templates/layouts/*.html` compartidos (extiende el layout base).
- **Usada por**: navegación del portal y menú del panel (enlace a `ayuda:*`).
- Registrada en `config/settings/base.py` (`INSTALLED_APPS`, `apps.ayuda.apps.AyudaConfig`) y en `config/urls.py` (`path('ayuda/', ...)`).

## Notes

- Sin modelos de datos: no aplica `data.md` ni `states.md`.
- Sin flujos de estado ni transacciones: no aplica `flows.md`.
- Todas las vistas heredan de `django.views.generic.TemplateView` y solo establecen `title`, `parent` y `segment` en el contexto.
