# 047-dashboard-legal — requisitos

## S1 - Acceso
- Superuser o cualquier permiso de vista del módulo Legal accede a `dashboard:legal`.
- Un usuario del grupo `Clientes` que no sea superuser no accede, aunque tenga el permiso.
- Sin sesión redirige al login.

## S2 - Contenido
- KPIs: contratos vigentes, por vencer en 30 días, vencidos y solicitudes pendientes.
- Tabla de próximos vencimientos con contrato, cliente, fecha y días restantes (máximo 5).
- Tablas de solicitudes ARCO/ARCOP e información pública pendientes o en proceso (máximo 5 cada una).
- Los contratos desactivados (`record_active=False`) no cuentan en ninguna métrica ni lista.
- Estados vacíos explícitos cuando no hay contratos ni solicitudes.

## S3 - Routing
- `dashboard:index` incluye Legal entre los perfiles disponibles.
- Un usuario con solo perfil Legal se redirige directo a `dashboard:legal`.

## S4 - UI
- Template Tabler con `dashboard-console.css`, responsive y badges `bg-*-lt`.
- Los KPI no se repiten como tarjetas: el detalle aporta información distinta.
- Los enlaces a listados y detalles se ocultan cuando falta el permiso de vista.

## S5 - Verificación
- Tests de acceso, contexto, hub y template; `check`, `ruff`, `djlint` y suite completos.
