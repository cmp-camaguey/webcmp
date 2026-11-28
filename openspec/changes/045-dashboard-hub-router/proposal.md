# 045-dashboard-hub-router — propuesta

## Motivación
Eliminar el dashboard General mezclado y hacer que cada usuario llegue a su dashboard por perfil desde una sola entrada Dashboard.

## Solución
1. `dashboard:index` actúa como router: superuser -> Sistema, perfil único -> su dashboard, multi-perfil -> hub simple, cliente -> dashboard de cliente.
2. Dashboard de cliente desde cero (`/dashboard/cliente/`).
3. Hub simple para multi-perfil desde cero.
4. Menú Dashboard pasa a ser un enlace único, sin dropdown General/Comercial/Meteorología/Sistema.
5. Se retira el contenido legacy mezclado del General.

## Criterios de aceptación
- Dashboard es un solo enlace; lleva al dashboard correspondiente por perfil.
- Superuser/admin va a Sistema.
- Usuario con un solo perfil va directo a su dashboard.
- Usuario con varios perfiles ve hub simple con sus dashboards disponibles.
- Cliente ve dashboard de cliente propio.
- No se muestra el General legacy mezclado.
- Tests/check/ruff/djlint verdes.
