---
title: Data classification
owner: TBD
sources:
  - apps/core/institutional_pages.py
  - apps/commercial/models.py
  - apps/meteo/models.py
  - apps/user_auth/models.py
verified: 7d34c59a
status: current
---

# Data classification — Centro Meteorológico Provincial Camagüey

Personal-data categories handled by the system, per the privacy policy (`apps/core/institutional_pages.py`) and the model definitions.

| Category | Data | Lives in | Who can read | Retention |
|---|---|---|---|---|
| Newsletter subscribers | email, subscription origin, confirmation date, status | `EmailRecipientList` / `Recipient` (`apps.core`) | Authenticated staff; public subscription form | Until unsubscribed (`NOTIFICATIONS_RETENTION_*`, `config/settings/base.py`) |
| Portal administrators | username, email, first/last name, optional avatar, `is_ldap`, newsletter preference | `User` + `Profile` (`apps.user_auth`) | The user; staff with `change_user`/`change_profile` | Active account; soft-deleted per business rules |
| Commercial customers | fiscal data: REEUP, NIT, bank account, `client_type` (natural/jurídica), address, phone | `Customer` (`apps.commercial.models.py`) | The customer's user; staff with commercial permissions | Active; soft delete (`record_active=True`) |
| Service subscriptions | subscription lifecycle, linked customer/service/invoice, PDF certificate | `ServiceSubscription`, `Invoice`, `Certificate` (`apps.commercial.models.py`) | The customer's user; commercial staff | States `requested → pending → paid → expired`; soft delete |
| Meteorological users | forecast/warning/report authors and recipients; email recipient lists | `Warning.email_recipient_list`, `WeatherReport` (`apps.meteo.models.py`) | Meteorology staff | `Warning.valid_until`; `Warning` is physically deleted, not soft-deleted |

## Handling rules

- Soft delete: business models with sensitive data filter `record_active=True` (`Customer`, `Service`, `ServiceSubscription`, `Invoice`, `Contract`, `Certificate`). The default manager does **not** exclude automatically; queries must filter explicitly (`AGENTS.md`).
- `Warning` is physically deleted: protection is the `delete_warning` permission, not `record_active` (`AGENTS.md`).
- `InvoiceItem` has no forced soft delete (transacional/auxiliary model).
- Secrets never in repo: `.env`, `.env.lock`; `SECRET_KEY` is encrypted at rest and decrypted via `ENCRYPTION_KEY` (`config/settings/base.py:load_secret_key`).

## Open questions

| Question | Owner | Status |
|---|---|---|
| Formal GDPR/LOPD classification and lawful basis per category | `legal-team` | `TBD` |
| Customer data retention after contract expiry | `commercial-team` | `TBD` |

> Inferred: customer and subscription data are the highest-sensitivity categories because they contain Cuban fiscal identifiers (REEUP, NIT, bank account).
