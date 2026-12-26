---
title: Threat model
owner: TBD
sources:
  - config/settings/base.py
  - config/settings/production.py
  - apps/core/middleware.py
  - deploy/nginx/webcmp.conf.example
verified: 06153b6e
status: current
---

# Threat model — Centro Meteorológico Provincial Camagüey

STRIDE per trust boundary. Boundaries are the public portal, the admin dashboard, the REST API, LDAP, SMTP e-mail, and the Nginx TLS termination.

| Boundary | Threat (STRIDE) | Mitigation in code |
|---|---|---|
| Public portal (Nginx → Django) | Spoofing: forged host in email links | `SITE_URL` is the canonical host for outgoing mail, never `request.get_host()` (`config/settings/base.py`) |
| Public portal | Tampering: static/media served insecurely | WhiteNoise compressed manifest storage in production; Nginx serves `/static/` and `/media/` (`config/settings/production.py`, `deploy/nginx/`) |
| Admin dashboard | Repudiation: unattributed changes | `CurrentRequestMiddleware` captures IP/User-Agent into a `ContextVar` for audit logging (`apps/core/middleware.py`) |
| REST API | Spoofing / tampering | `DjangoModelPermissionsOrAnonReadOnly`; throttling 100/h anonymous, 1000/h authenticated (`config/settings/base.py:REST_FRAMEWORK`) |
| REST API | Information disclosure | `PageNumberPagination`, `PAGE_SIZE = 50` limits enumeration |
| LDAP directory | Spoofing / disclosure | Optional `LDAP3Backend`; `LDAP_BIND_PASSWORD` never stored in repo (`deploy/install.sh`, `apps/core/env_config.py`) |
| SMTP e-mail | Disclosure | Production rejects console/insecure backends (`SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `config/settings/production.py`) |
| Maintenance mode | Denial of service | `MaintenanceModeMiddleware` exempts `/login/` and `/logout/` so an admin can still sign in (`apps/core/middleware.py`) |

## Open questions

| Question | Owner | Status |
|---|---|---|
| Penetration-test cadence and scope | `security-team` | `TBD` |
| WAF / DDoS protection beyond DRF throttling | `ops-team` | `TBD` |

> Inferred: the strongest trust boundary is Nginx TLS termination; Django itself terminates TLS only in the Docker lab (self-signed certs).
