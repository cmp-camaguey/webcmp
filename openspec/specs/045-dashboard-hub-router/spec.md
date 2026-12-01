# 045-dashboard-hub-router — requisitos

## S1 - Routing por perfil
- `dashboard:index` redirige a Sistema para superuser.
- Redirige al dashboard del perfil cuando el usuario tiene exactamente uno.
- Renderiza hub simple cuando tiene varios perfiles.
- Redirige/muestra dashboard de cliente para clientes.

## S2 - Dashboard cliente
- Existe dashboard cliente con sus suscripciones/facturas/estado, desde cero.
- Solo accesible para clientes autenticados.

## S3 - Menú y General
- Menú Dashboard es un enlace único al router.
- No se expone el General legacy mezclado.

## S4 - Verificación
- Tests cubren routing, acceso, menú/render y regresiones.
- `check/ruff/djlint/tests` verdes.
