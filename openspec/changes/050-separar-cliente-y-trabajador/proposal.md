# 050-separar-cliente-y-trabajador — propuesta

## Motivación

Un cliente del portal no es un trabajador del centro. El código no sostiene esa
frase en dos sentidos.

**El alcance interno no depende de `is_staff`.** `is_staff` se consulta solo en
el enrutado de dashboards (`apps/dashboard/views/dashboard/dashboard.py:70`) y en
el redirect del login (`apps/user_auth/views/login.py:39`). Los
`PermissionRequiredMixin` no lo miran. Comprobado con el cliente de test: un
usuario con `is_staff=False` y el grupo `Comercial - Ver` recibe `200` en
`/commercial/clientes/` y en `/commercial/certificados/`. Los permisos de módulo
y de estación, sin staff, son acceso real por URL y no un dato inerte.

**Nada impide ser cliente y trabajador a la vez.** `UserUpdateForm` arma los
radios de módulo y la card de estación para cualquier usuario destino sin mirar
si tiene `Customer`; la card «Cliente del portal» crea el perfil sin mirar si el
usuario ya tiene alcance. Es el estado que produjo el caso reportado: un cliente
con `Comercial - Gestionar`. Con `Comercial - Ver` obtiene
`commercial.view_subscription` y ve las suscripciones de todos los clientes.

Además:

- El dashboard del cliente existe (`ClientDashboardView`, `pages/dashboard/cliente.html`)
  pero no muestra certificados: el titular puede descargar el PDF de un
  certificado suyo (`apps/commercial/views/certificates.py:87`), y ninguna
  plantilla del área cliente enlaza a él. El permiso está; el camino no.
- `templates/includes/dashboard/cliente_suscripciones.html` no lo incluye nadie.
- `templates/includes/dashboard/form_card.html` fija `col-12`: en el formulario de
  edición de usuario todas las cards son columnas de ancho completo, apiladas, y
  el espacio horizontal se desperdicia.

## Solución

1. `is_staff` como compuerta del alcance interno: un backend que no proyecta
   permisos de grupo sin staff, y `GrantBackend` que no proyecta grants sin
   staff. Un solo lugar decide; `has_perm` y `get_all_permissions` coinciden.
   Asignar alcance enciende `is_staff` en el mismo guardado, y `is_staff` deja de
   marcar a un usuario como intocable para el manager delegado: con la compuerta
   puesta, todo trabajador es staff y esa protección habría dejado el alcance
   compartido sin uso.
2. `UserUpdateForm` rechaza asignar módulo o estación a un usuario con
   `Customer`, y no muestra las cards de alcance para ese destino.
3. `CustomerCreateForUserView` rechaza crear el perfil de cliente a un usuario
   con alcance interno, con el mismo mensaje en espejo.
4. Apagar `is_staff` revoca el alcance: módulos, estación, sus grupos y sus
   `ModuleGrant`/`StationGrant` activos. Decisión del usuario: «si revocar».
5. Las cards de módulo y estación se muestran solo con `is_staff` encendido, y
   la de cliente solo si el actor es superusuario.
6. Un cliente con `Customer.record_active=False` conserva el acceso a su
   historial —suscripciones, facturas, certificados— pero `ServiceDetailView` le
   impide solicitar un servicio nuevo.
7. El dashboard del cliente suma «Mis certificados»; el formulario de edición
   agrupa sus cards en dos columnas donde el contenido lo permite.

## Criterios de aceptación

- Un usuario sin `is_staff` no obtiene ningún permiso de módulo ni de estación,
  ni por grupo ni por grant, y `/commercial/clientes/` le responde `403`.
- Un usuario con `Customer` no puede recibir alcance de módulo ni de estación, y
  un usuario con alcance no puede recibir `Customer`. Ambos rechazos valen por
  POST directo, no solo por la UI.
- Apagar `is_staff` deja al usuario sin grupos de módulo, sin grupo de estación y
  sin grants activos.
- Asignar un módulo o una estación a un usuario sin staff lo deja con
  `is_staff=True` y con el permiso realmente proyectado.
- Un manager delegado administra a un colega staff de su módulo; solo el
  superusuario queda fuera de su alcance.
- El cliente ve sus certificados en su dashboard y los descarga.
- Un cliente dado de baja sigue viendo su historial y no puede contratar un
  servicio nuevo, ni por POST directo.
- Las cards del formulario de edición ocupan dos columnas donde corresponde, sin
  romper los formularios que ya usan `form_card.html`.
- `check`, suite completa, `ruff`, `djlint` y `makemigrations --check --dry-run`
  en verde.
