# 046-legal-contracts — requisitos

## S1 - App Legal
- Existe `apps/legal` con el patrón estándar del proyecto.

## S2 - Contrato en Legal
- `Contract` y su queryset viven en `apps/legal`.
- La migración preserva datos y mueve la tabla/content type.

## S3 - Comercial read-only
- Comercial no crea/edita/elimina contratos.
- Facturación sigue validando vigencia.
- Dashboard Comercial muestra KPI de contratos vigentes/por vencer como lectura, según permiso.

## S4 - Permisos y UI
- Permisos `view/add/change/delete_contract` bajo app legal.
- Menú y rutas de contratos apuntan a Legal.

## S5 - Verificación
- Tests y checks verdes.
