---
title: Authentication
owner: TBD
sources:
  - apps/user_auth/**
  - apps/core/middleware.py
  - config/settings/base.py
  - apps/user_auth/views/users.py
verified: 06153b6e
status: current
---

# Authentication — Centro Meteorológico Provincial Camagüey

## Auth flow

Authentication is a chain, not a single backend:

1. **LDAP3Backend** (optional): only active when `LDAP_ENABLED` is set. Binds against the LDAP directory using `LDAP_SERVER_URI`, `LDAP_BIND_DN`, `LDAP_USER_SEARCH_BASE`, optional `LDAP_START_TLS`, and group mapping via `LDAP_STAFF_GROUP` / `LDAP_SUPERUSER_GROUP`. The interactive installer (`deploy/install.sh`) writes these into `.env`; the panel edits them through `apps/core/forms/env_config.py`.
2. **ModelBackend**: standard Django username/password authentication. Always present; used as the fallback when LDAP is not configured or the bind fails.
3. **Profile**: created per `User` by a `post_save` signal (`apps/user_auth/models.py`). LDAP users carry `is_ldap=True`.

Middleware layered on top of authentication:

- `CheckUserProfileMiddleware` (`apps/core/middleware.py`): redirects users whose profile is incomplete to `user_auth:profile_update`. Exempts login, logout, and profile-update so a user is never locked out.
- `MaintenanceModeMiddleware` (`apps/core/middleware.py`): renders `layouts/maintenance.html` with HTTP 503 when `SiteConfiguration.maintenance_mode` is on; exempts `/login/` and `/logout/`.

## Permissions

- `default_permissions = ()` on every business model; four custom permissions in Spanish: `view_*`, `add_*`, `change_*`, `delete_*`.
- Admin user management saves users with `StaffModelBackend` explicitly (`apps/user_auth/views/users.py:294`).

## Open questions

| Question | Owner | Status |
|---|---|---|
| Exact `AUTHENTICATION_BACKENDS` ordering and whether `StaffModelBackend` is registered globally | `user_auth-team` | `TBD` |
| LDAP group→staff/superuser mapping values | `user_auth-team` | `TBD` |

> Inferred: LDAP is optional and never the sole authentication path; `ModelBackend` always remains available as fallback.
