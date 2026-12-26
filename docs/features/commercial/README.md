---
title: Feature: Commercial
owner: TBD
sources:
  - apps/commercial/**
verified: 06153b6e
status: current
---

# Feature: Commercial — Centro Meteorológico Provincial Camagüey

## What it does

The `commercial` app manages commercial customers, services, subscriptions, invoices, contracts, and certificates for the Centro Meteorológico Provincial Camagüey.

- **Customer**: fiscal data for Cuban clients (REEUP, NIT, bank account), `client_type` (natural / jurídica).
- **Service**: public or commercial service with price in CUP, code, PDF, and image.
- **ServiceSubscription**: soft-deleted subscription lifecycle `requested → pending → paid → expired`.
- **Invoice / InvoiceItem**: billing with automatic amount calculation; `Invoice` soft-deleted, `InvoiceItem` is not.
- **Contract / Certificate**: commercial services with an associated PDF.

## Who uses it

- **Commercial staff**: create and manage customers, services, subscriptions, invoices, contracts, and certificates from the admin dashboard.
- **Customers**: view and pay their subscriptions/invoices.

## Components (C4 level 3)

```mermaid
flowchart TD
    subgraph "UI Layer"
        dash[Dashboard<br/>`templates/pages/`]
    end

    subgraph "Business Logic"
        com[Commercial app<br/>`apps/commercial/`]
        core[Core utilities<br/>`apps/core/`]
    end

    subgraph "Data Layer"
        db[PostgreSQL<br/>via Django ORM]
        media[PDFs and images<br/>`media/`]
    end

    subgraph "Related Apps"
        api[API REST<br/>`apps/api/`]
        ua[User auth<br/>`apps/user_auth/`]
    end

    dash -->|HTTP requests| com
    com -->|Queries/Updates| db
    com -->|Reads/writes files| media
    com -->|Uses FileHandlerMixin, SoftDeleteModel| core
    com -->|Endpoints served| api
    com -->|Customer linked to User| ua

    style com fill:#fff3e0,stroke:#f57c00,stroke-width:2px
    style db fill:#e8f5e9,stroke:#388e3c,stroke-width:2px
    style media fill:#e3f2fd,stroke:#1976d2,stroke-width:2px
```

## External dependencies

| Dependencia | Tipo | Descripción |
|---|---|---|
| `FileHandlerMixin` | Mixin (`apps.core.models`) | File management for models with `FileField`/`ImageField` |
| `SoftDeleteModel` | Mixin (`apps.core.models`) | Logical delete via `record_active=True` |
| `drf-spectacular` | API | OpenAPI schema for `/api/services/` |
| `Pillow` | Image | Image processing (via `strict_pillow` validator) |

## Links

- [Data model](#) → `docs/features/commercial/data.md`
- [States and transitions](#) → `docs/features/commercial/states.md`
- [Critical flows](#) → `docs/features/commercial/flows.md`
- [Glossary: Customer, Service, ServiceSubscription, Invoice, Contract, Certificate](#) → `docs/glossary.md`

## Open questions

| Question | Owner | Status |
|---|---|---|
| Billing currency precision and rounding rule (CUP) | `commercial-team` | `TBD` |
| Payment provider integration for subscriptions | `commercial-team` | `TBD` |
