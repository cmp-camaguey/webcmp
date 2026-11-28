# 046-legal-contracts — propuesta

## Motivación
Separar la responsabilidad legal de la comercial: el área Legal es dueña de contratos; Comercial solo consulta vigencia para facturar.

## Solución
1. Crear `apps/legal` con patrón estándar y permisos propios.
2. Mover `Contract`/`ContractQuerySet` de `apps.commercial` a `apps/legal`, preservando datos mediante migraciones.
3. Mover forms/views/urls/templates/admin/tests de contratos a Legal.
4. Comercial mantiene consulta read-only de vigencia para facturación; dashboard Comercial muestra KPI de vigencia/estado sin gestión.
5. Menú y rutas de contratos apuntan a Legal; roles incluyen `legal.contract`.

## Criterios de aceptación
- Existe `apps/legal` con permisos `view/add/change/delete_contract`.
- `Contract` vive en Legal y los datos se preservan.
- Facturación sigue validando vigencia de contratos.
- Comercial no gestiona contratos; solo lectura de vigencia/KPI.
- Menú Legal incluye Contratos; Comercial no.
- Tests/check/ruff/djlint/makemigrations verdes.
