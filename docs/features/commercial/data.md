---
title: Commercial — data model
owner: TBD
sources:
  - apps/commercial/models.py
verified: 7d34c59a
status: current
---

# Commercial — data model

```mermaid
erDiagram
    Customer ||--o{ ServiceSubscription : owns
    Customer ||--o{ Invoice : receives
    Service ||--o{ ServiceSubscription : subscribed_to
    Service ||--o{ Contract : contracted_by
    ServiceSubscription ||--|| Invoice : generates
    ServiceSubscription ||--|| Certificate : certifies
    Invoice ||--|{ InvoiceItem : contains
    InvoiceItem }|..|| Service : prices
    Contract ||--o{ Certificate : issues
```

## Data dictionary

### Customer (`apps/commercial/models.py:Customer`)
Soft delete (`SoftDeleteModel`), UUID primary key.

| Field | Type | Meaning | Valid values | Who writes |
|---|---|---|---|---|
| `uuid` | UUID | Primary key | UUID | System |
| `client_type` | Char | Natural or juridical person | `natural`, `juridica` | Customer / staff |
| `reeup` | Char | REEUP fiscal code | validated (`validate_reeup`) | Staff |
| `nit` | Char | NIT fiscal code | validated (`validate_nit`) | Staff |
| `account` | Char | Bank account | validated (`validate_account`) | Staff |
| `agency_bank` | Char | Bank agency | | Staff |
| `address` / `phone` | Char | Contact | | Staff |
| `record_active` | Boolean | Soft-delete flag | true/false | System |

### Service (`Service`)
Soft delete + `FileHandlerMixin` (`file_fields` defined). Price in CUP, code, PDF, image.

### ServiceSubscription (`ServiceSubscription`)
Soft delete + `FileHandlerMixin`. States: `requested → pending → paid → expired`.

### Invoice (`Invoice`)
Soft delete + `FileHandlerMixin`. Automatic amount calculation from items.

### InvoiceItem (`InvoiceItem`)
No forced soft delete (transactional/auxiliary model). Links to `Invoice` and prices a `Service`.

### Contract / Certificate (`Contract`, `Certificate`)
Soft delete + `FileHandlerMixin`. Certificate has an associated PDF.

## Money

- Currency: CUP (Cuban peso).
- Precision / rounding rule: **TBD** — see open questions.

## Open questions

| Question | Owner | Status |
|---|---|---|
| Currency precision, rounding rule, and where rounding happens | `commercial-team` | `TBD` |
