---
title: Error catalog
owner: TBD
sources:
  - config/urls.py
  - apps/core/utils.py
  - apps/core/middleware.py
verified: 1fe89846
status: current
---

# Error catalog — Centro Meteorológico Provincial Camagüey

HTTP error handling is declared centrally in `config/urls.py`:

| Handler | View | Behavior |
|---|---|---|
| `handler400` | `My400View` (`apps/core/utils.py`) | Bad request |
| `handler403` | `My403View` (`apps/core/utils.py`) | Forbidden |
| `handler404` | `My404View` (`apps/core/utils.py`) | Not found |
| `handler500` | `My500View` (`apps/core/utils.py`) | Server error |

These render project templates; Nginx is told that Django draws the 500 page (`deploy/nginx/webcmp.conf.example`).

## Maintenance mode (503)

`MaintenanceModeMiddleware` (`apps/core/middleware.py`) renders `layouts/maintenance.html` with HTTP **503** when `SiteConfiguration.maintenance_mode` is on and the user is not a superuser. `/login/` and `/logout/` are always exempt so an admin can sign in or out during an outage.

## Auth errors

- LDAP-authenticated users cannot change their password through the portal: "No puedes cambiar tu contraseña porque estás autenticado mediante LDAP." (`apps/user_auth/views/password.py:36`)
- Incomplete profile redirects to `user_auth:profile_update` (`CheckUserProfileMiddleware`), exempting login/logout/profile-update.

## Open questions

| Question | Owner | Status |
|---|---|---|
| Whether `My400View`/`My403View`/`My404View`/`My500View` log errors or only render | `core-team` | `TBD` |
| 500 alerting / incident on-call route | `ops-team` | `TBD` |
