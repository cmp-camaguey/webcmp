# Documentation Map — Centro Meteorológico Provincial Camagüey

Este es el mapa central de toda la documentación del proyecto. Cada documento está
grounded en código: cada señalamiento apunta al archivo, símbolo o comando que lo
describe.

## Documentos por tipo

| Categoría | Ruta | Descripción |
|---|---|---|
| **Arquitectura** | `docs/architecture/` | C4 context, containers, deployment, NFRs |
| **ADRs** | `docs/adr/` | Architecture decision records (numeración global) |
| **Seguridad** | `docs/security/` | Auth, clasificación de datos, threat model |
| **Operaciones** | `docs/operations/` | Local setup, deploy & rollback, config, errors, monitoreo |
| **API** | `docs/api/` | Contratos de API generados |
| **Features** | `docs/features/<nombre>/` | Docs por feature: README, data, states, flows |
| **Glosario** | `docs/glossary.md` | Términos definidos, link desde otros docs |

## Cómo usar este mapa

- Empezá acá para entender la disposición del proyecto.
- Cada documento incluye un campo `verified` en el front matter: el hash corto del
  commit de git en que se verificó por última vez contra sus fuentes.
- Si un documento dice `TBD` para un valor, significa que la información no pudo
  groundarse en código — preguntá al owner o revisá la sección **Open questions**.
- Link al glosario (`docs/glossary.md`) para los términos definidos; otros docs
  link a él en vez de repetir definiciones.

## Documentos

- `docs/architecture/c4-context.md` — Diagrama de contexto (C4 nivel 1)
- `docs/architecture/c4-containers.md` — Diagrama de contenedores (C4 nivel 2)
- `docs/architecture/deployment.md` — Despliegue y flujo de actualización (systemd + Docker)
- `docs/architecture/nfr.md` — Requisitos no funcionales
- `docs/security/auth.md` — Flujo de autenticación y backends
- `docs/security/data-classification.md` — Categorías de datos personales y manejo
- `docs/security/threat-model.md` — STRIDE por borde de confianza
- `docs/glossary.md` — Términos y definiciones
- `docs/operations/local-setup.md` — Setup local (sin Docker y con Docker, perfil de producción)
- `docs/operations/deploy-and-rollback.md` — Proceso de deploy y rollback
- `docs/operations/config.md` — Variables de entorno y feature flags
- `docs/operations/errors.md` — Catálogo de errores HTTP
- `docs/operations/monitoreo.md` — Monitoreo RUM, métricas HTTP, retención y poda
- `docs/api/README.md` — Contratos de API generados (drf-spectacular)
- `docs/features/meteo/README.md` — Vistazo de la feature meteo
- `docs/features/meteo/data.md` — Entidades meteo y diccionario de datos
- `docs/features/meteo/states.md` — Ciclos de vida meteo
- `docs/features/meteo/flows.md` — Flujos críticos meteo
- `docs/features/commercial/README.md` — Vistazo de la feature commercial
- `docs/features/commercial/data.md` — Entidades commercial y diccionario de datos
- `docs/features/commercial/states.md` — Ciclos de vida commercial
- `docs/features/commercial/flows.md` — Flujos críticos commercial
- `docs/features/ayuda/README.md` — Ayuda pública (visitantes y clientes) y ayuda del panel (staff)

## Quick links

- [Arquitectura](#) → `docs/architecture/`
- [Seguridad](#) → `docs/security/`
- [Operaciones](#) → `docs/operations/`
- [Contratos de API](#) → `docs/api/`
- [Feature: meteo](#) → `docs/features/meteo/README.md`
- [Feature: commercial](#) → `docs/features/commercial/README.md`
- [Glosario](#) → `docs/glossary.md`

No hay ADRs todavía: ninguna decisión registrada en este repo requirió uno. Agregá
`docs/adr/NNNN-titulo.md` cuando se tome una decisión.

---

*Verificá el campo `verified` de cada documento. Si encontrás un documento desactualizado
(fuentes cambiadas desde `verified`), ejecutá `node scripts/docs-check.mjs` desde la
raíz del repositorio.*
