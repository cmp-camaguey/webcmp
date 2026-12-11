# 050-separar-cliente-y-trabajador — diseño

## D1 — Dónde vive la compuerta `is_staff`

Tres candidatos y por qué gana el backend:

| Lugar | Problema |
|---|---|
| Middleware por ruta | Exige una lista de prefijos del panel, frágil ante rutas nuevas, y no distingue área interna de cliente por permiso sino por URL |
| Mixin en cada vista | No hay mixin común: `PermissionRequiredMixin` se usa suelto en ~40 vistas; tocarlas todas deja la regla repartida |
| Backend de autenticación | Un solo punto, y es exactamente donde el dato se vuelve autorización |

`User.get_all_permissions()` recorre todos los backends y une. Los permisos de
módulo y de estación llegan por dos vías que hay que cerrar por separado, porque
`create_role_groups` escribe `Permission` reales en los grupos:

1. `apps/user_auth/backends.py` — `StaffModelBackend(ModelBackend)` devuelve
   `set()` en `get_all_permissions` y `get_group_permissions` cuando
   `is_staff=False`. Reemplaza a `ModelBackend` en
   `AUTHENTICATION_BACKENDS`, en la rama con y sin LDAP.
2. `GrantBackend.get_all_permissions` — misma guarda, para los `ModuleGrant` y
   `StationGrant`.

Cerrar solo `GrantBackend` no alcanza: el caso reportado usa un grupo, y ese
permiso lo entrega `ModelBackend`. Cerrar solo el grupo no alcanza para los
grants.

La compuerta no toca `authenticate` ni `get_user`: `is_staff` decide permisos,
no la posibilidad de iniciar sesión.

El backend cierra `has_perm`, pero no todas las decisiones pasan por un permiso:
el listado de usuarios, el alta, la administración de grants y la jefatura de
estación deciden con `scopes`. Por eso `scopes` expone el alcance en dos vistas y
la compuerta vive en la proyección:

- `module_grants` / `station_grants` — lo concedido. Pasan por `staff_gate` y son
  lo que consumen menús, filtros y `scopes.can_*`. Si el backend no concede, la UI
  tampoco ofrece.
- `stored_module_grants` / `stored_station_grants` — lo guardado. Describen filas,
  no permisos, y alimentan tres cosas: el aviso de lo que se pierde al apagar
  staff, la auditoría de estaciones y la exclusión cliente ↔ alcance.

La distinción importa porque una cuenta que perdió staff conserva sus filas. Si el
aviso leyera lo concedido, diría que no se pierde nada mientras el guardado revoca
grants. Y si la cobertura del manager se midiera contra lo concedido, un trabajador
con alcance dormido parecería vacío: el manager le asignaría un módulo, el guardado
encendería staff y despertaría permisos que nadie revisó. `_covers_scope` y
`is_managed_by_creator` miden contra lo guardado.

Consecuencia asumida: una cuenta con alcance guardado y sin staff no la administra
ningún manager, aunque el alcance esté dentro del suyo. La administra el
superusuario, que ve la ficha completa. Es el precio de que un alcance dormido no
reviva por un guardado lateral.

## D2 — Revocar al apagar `is_staff`

Decisión del usuario: «si revocar».

El alcance se revoca en el mismo guardado, dentro de la transacción de
`UserUpdateForm.save()`:

- `planned_groups()` deja de incluir los grupos de módulo y el de estación.
- `_sync_module_grants` y `_sync_station_grant` no alcanzan porque iteran el
  alcance del actor: con `is_staff` apagado se revoca explícito, sin depender de
  qué módulos administra quien guarda.

La alternativa —preservar oculto— deja privilegios que reviven solos al volver a
encender el switch, sin revisión. El aviso en la card enumera lo que se pierde
antes de guardar.

No hay migración de datos: la compuerta de D1 neutraliza los grants de usuarios
sin staff que ya existan, y el primer guardado del formulario los revoca.

## D2b — `is_staff` deja de proteger del manager delegado

048 definió `_out_of_reach(target) = target.is_superuser or target.is_staff`:
un manager delegado no tocaba a otro staff. Con 050 esa regla se contradice sola.

Un usuario sin `is_staff` no obtiene ningún permiso (D1), así que todo
trabajador con alcance es staff. Si staff siguiera fuera del alcance, el manager
solo podría administrar usuarios sin permisos y `_shared_scope` —el mecanismo de
048— quedaría sin uso: el alcance compartido solo existe entre trabajadores.

La frontera pasa a ser `target.is_superuser`. Lo que impide la escalada sigue
siendo `_shared_scope` y `_covers_scope`: el manager edita dentro de su módulo y
hasta su propio nivel, no más. El test
`test_manager_cannot_touch_superuser_or_staff` se parte en dos: superusuario
sigue fuera de alcance, y el colega staff del mismo módulo pasa a ser
administrable.

## D2c — Asignar alcance enciende `is_staff`

Si el formulario deja asignar un módulo sin staff, el permiso se guarda y no se
proyecta: exactamente el desajuste que S1 prohíbe. `UserUpdateForm.save()`
enciende `is_staff` cuando las membresías resultantes incluyen un grupo de
módulo o de estación. Apagar el switch revoca primero (D2), así que la revocación
no se deshace sola.

## D3 — Exclusión cliente ↔ alcance, en los dos sentidos

- **Sentido A (dar alcance a un cliente):** `UserUpdateForm.clean()`. El destino
  se detecta por `Customer` (la relación, no un grupo, desde 049). El formulario
  pone `module_groups` en vacío, deshabilita la estación y agrega un
  `ValidationError` no-field cuando el POST trae alcance. La card de módulo y la
  de estación no se renderizan para ese destino.
- **Sentido B (crear cliente a alguien con alcance):**
  `CustomerCreateForUserView.dispatch()`, junto a la guarda que ya rechaza un
  segundo perfil. El mensaje nombra los módulos o la estación que hay que
  revocar.
- El alta pública no se toca: crea un usuario nuevo.

El superusuario conserva la salida: revocar el alcance y después vincular el
`Customer` funciona en el mismo formulario.

## D4 — El cliente desactivado no solicita servicios

`Customer.record_active` es baja comercial. La relación sigue existiendo, así que
`hasattr(user, 'commercial_customer')` —la guarda que hoy usa
`ServiceDetailView.post`— deja pasar a un cliente dado de baja. Lo que hay que
separar son dos cosas distintas:

- **Ver su historial:** se autoriza por titularidad y sigue funcionando con
  `record_active=False`. Un cliente que se fue conserva sus facturas.
- **Solicitar uno nuevo:** se corta en `ServiceDetailView.post`, antes de crear
  nada, con un mensaje que nombra la baja.

La guarda va en la vista y no en un permiso: no hay permiso de cliente, y el
registro del `Customer` es el único dato que dice si puede contratar.

## D5 — Presentación

- `form_card.html` gana `card_col_class` (por defecto `col-12`, comportamiento
  actual intacto) y `h-100` en la card para que dos columnas de la misma fila
  queden de la misma altura. El formulario de usuario lo usa con
  `col-12 col-xl-6` en las cards cortas.
- Las cards de alcance llevan `card_col_id` y un bloque `extrajs` que las alterna
  con el switch `#id_is_staff`. Ocultar no es la guarda: D2 revoca en el
  servidor.
- La card de módulos pasa a una grilla de dos columnas desde `xl`. Cada módulo va
  en su propio recuadro (`border rounded-3 p-3`), el mismo patrón que los tiles de
  «Estado de la Cuenta»: en una celda angosta el nombre a la izquierda dejaba
  media card vacía, y el recuadro delimita el grupo de radios sin depender de la
  separación del grid. Con un solo módulo administrable se mantiene a ancho
  completo.
- La card «Cliente del portal» se muestra a cualquier actor cuando el destino ya
  es cliente, con el estado y sin acciones, porque D3 le quita al formulario la
  sección de permisos y el actor necesita la razón. Las acciones —crear el perfil,
  abrir el cliente— siguen siendo del superusuario: `CustomerUpdateView` rechaza a
  cualquier otro actor, así que un enlace visible sería un 403.
- El dashboard del cliente suma una card de certificados con
  `Certificate.objects.filter(subscription__customer=customer, record_active=True)`,
  ordenada por `issued_date`, y enlace a `commercial:certificado_pdf`.
- Se elimina `templates/includes/dashboard/cliente_suscripciones.html`.

## D6 — Identidad y borrado quedan fuera de la delegación

Con D1 todo trabajador es staff, y `_out_of_reach` deja fuera solo al
superusuario. Eso hace operativo el alcance compartido de 048: un manager con
`<Módulo> - Gestionar` administra a un colega que comparte el módulo. Pero
`can_manage_profile`, al exigir cubrir todo el alcance, también le habilitaba
cambiar el correo y borrar la cuenta.

Cambiar el correo no da permisos nuevos cuando el actor ya cubre todo el alcance
del destino, pero habilita el restablecimiento público de contraseña: el actor
entra como el otro y `log_action` registra sus cambios a nombre del titular. La
falsificación de la auditoría es el problema, no la escalada.

Por eso la delegación administra permisos, no identidades:

- `scopes.can_change_email` es falso para quien no es superusuario cuando el
  destino tiene alcance interno (`has_internal_scope`: grupo o grant de módulo o
  de estación). `UserUpdateForm` deshabilita el campo y lo reafirma en `clean()`,
  así el POST directo no lo cambia.
- `scopes.can_delete_user` exige superusuario para cualquier cuenta con alcance
  interno. El resto de `can_manage_profile` (nombres, `is_active`, niveles de su
  módulo, roles de su estación) sigue en manos del manager.

Se corta por alcance y no por `is_staff` porque `is_staff` ya no distingue: es la
compuerta de todos. Una cuenta sin alcance —un cliente, o un alta recién creada—
la sigue administrando quien la creó, como en 048.

## Riesgos

- **Tests que crean usuarios sin staff y esperan permisos.** Con D1 esos permisos
  desaparecen. Cada uno pasa a crear el usuario con `is_staff=True`: describía un
  estado que la regla prohíbe. Se corren primero los labels `user_auth`,
  `commercial`, `meteo`, `dashboard`, `core` y `legal` para medir el alcance antes
  de la suite completa.
- **LDAP.** `LDAP3Backend` sincroniza `is_staff` desde el grupo configurado. Un
  usuario que pierde la membresía LDAP pierde el alcance, que es la semántica
  buscada.
