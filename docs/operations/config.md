---
title: Configuration
owner: TBD
sources:
  - config/settings/base.py
  - config/settings/dev.py
  - config/settings/production.py
  - config/settings/testing.py
  - scripts/generate_env.py
verified: 7d34c59a
status: current
---

# Configuration — Centro Meteorológico Provincial Camagüey

Environment variables and feature flags. Every profile (`dev`, `testing`, `production`) loads `.env` via `config/settings/base.py:ENV_FILE_PATH`, then overrides environment-specific values.

## Database (mandatory PostgreSQL in all profiles)

| Variable | Meaning | Default | Notes |
|---|---|---|---|
| `DB_ENGINE` | Database engine | (required) | Only `postgresql` accepted; `sqlite3` is rejected at startup (`config/settings/base.py:get_database_config`) |
| `DB_NAME` / `DB_USER` / `DB_PASS` / `DB_HOST` | Connection credentials | (required) | All four required |
| `DB_PORT` | Port | `5432` | |
| `DB_SSL_MODE` | SSL mode | `prefer` | `verify-ca`/`verify-full` need `DB_SSL_ROOT_CERT` |

`DB_ENGINE` must be present or startup fails with `ImproperlyConfigured` — there is no silent SQLite fallback.

## Security / cryptography

| Variable | Meaning | Default | Notes |
|---|---|---|---|
| `SECRET_KEY` | Encrypted Django secret | (required) | Decrypted with `ENCRYPTION_KEY` (`load_secret_key`) |
| `ENCRYPTION_KEY` | Key to decrypt `SECRET_KEY` | (required) | Loaded by systemd `EnvironmentFile=-/etc/webcmp/encryption.env` in production |
| `ALLOWED_HOSTS` | Allowed hosts | `localhost,127.0.0.1` | Comma-separated |
| `CSRF_TRUSTED_ORIGINS` | Trusted CSRF origins | `http://localhost:8000,http://127.0.0.1:8000` | Comma-separated |
| `PRODUCTION` | Selects production profile | unset | Set via systemd `Environment=PRODUCTION=1`; no other path activates it |

## Site and mail

| Variable | Meaning | Default | Notes |
|---|---|---|---|
| `SITE_URL` | Canonical public URL (with trailing slash) | `http://localhost:8000/` | Mandatory in production; used for all outgoing mail links |
| `EMAIL_BACKEND` / `EMAIL_HOST` / … | SMTP configuration | — | Production rejects console and insecure backends |
| `DEFAULT_FROM_EMAIL` | Sender address | — | |

## Feature flags

| Variable | Meaning | Default |
|---|---|---|
| `DEBUG` | Debug mode | `False` |
| `USE_REDIS_CACHE` / `REDIS_URL` | Redis cache | `False` / `redis://127.0.0.1:6379/1` |
| `NOTIFICATIONS_ENABLED` | Operational notifications | `True` |
| `NOTIFICATIONS_RETENTION_READ` | Days a read notification is kept | `30` |
| `NOTIFICATIONS_RETENTION_UNREAD` | Days an unread notification is kept | `90` |
| `NOTIFICATIONS_MAX_VISIBLE` | Navbar dropdown entries | `10` |
| `NOTIFICATIONS_WARNING_HORIZON_HOURS` | Hours before a `Warning` expiry to alert | `48` |
| `INVOICE_PENDING_REMINDER_DAYS` | Days before first unpaid-invoice reminder | `7` |
| `CONTRACT_EXPIRY_WARNING_DAYS` | Days before contract expiry to alert | `30` |
| `EMERGENCY_BANNER_ENABLED` | Public emergency banner | `True` |
| `CSP_REPORT_ONLY` | CSP report-only mode | `False` |
| `UPDATE_LOG_FILE` | Deploy log file shown in panel | dev example log |

## LDAP

| Variable | Meaning |
|---|---|
| `LDAP_ENABLED` | Activate LDAP authentication |
| `LDAP_SERVER_URI`, `LDAP_START_TLS` | LDAP server and TLS |
| `LDAP_BIND_DN`, `LDAP_BIND_PASSWORD` | Bind credentials |
| `LDAP_USER_SEARCH_BASE`, `LDAP_GROUP_SEARCH_BASE` | Search bases |
| `LDAP_STAFF_GROUP`, `LDAP_SUPERUSER_GROUP` | Group → privilege mapping |

## FTP observations

| Variable | Meaning | Default |
|---|---|---|
| `FTP_OBS_HOST` / `FTP_OBS_USER` / `FTP_OBS_PASS` | SYNOP observation FTP | (required when used) |
| `FTP_OBS_PORT` | FTP port | `990` |

## How `.env` is generated

`python scripts/generate_env.py --development` (dev) or `--production` (server). The installer writes `LDAP_*`, `FTP_OBS_*`, and SMTP values interactively. `SECRET_KEY`/`ENCRYPTION_KEY` pairs are preserved if they still decrypt; otherwise regenerated.

## Open questions

| Question | Owner | Status |
|---|---|---|
| Required env var set per profile (dev vs production) | `ops-team` | `TBD` |
| `DB_SSL_MODE` value used in production | `ops-team` | `TBD` |
