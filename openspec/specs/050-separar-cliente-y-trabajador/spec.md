# 050-separar-cliente-y-trabajador — requisitos delta

## S1 - El alcance interno exige `is_staff`

- Un usuario con `is_staff=False` no obtiene permisos de módulo ni de estación,
  tenga el grupo `<Módulo> - <Nivel>`, el grupo `Estacion <número> - <rol>` o un
  `ModuleGrant`/`StationGrant` activo.
- `has_perm`, `get_all_permissions` y los menús consultan la misma proyección:
  no hay permiso en la UI que el servidor no conceda, ni al revés.
- La compuerta cubre las decisiones que no pasan por un permiso: listado y alta de
  usuarios, administración de grants, jefatura de estación y filtros de datos. Un
  usuario sin `is_staff` con grupo de módulo o de estación guardado no entra a esas
  pantallas.
- La lectura del alcance guardado —para avisar qué se pierde, auditar estaciones o
  impedir que un trabajador sea cliente— no pasa por la compuerta: describe lo que
  hay, no lo que se concede.
- Encender `is_staff` devuelve el alcance que el usuario tenga guardado; el
  alcance no se borra por consultar.
- Asignar un nivel de módulo o una estación enciende `is_staff` en el mismo
  guardado: si no, la interfaz ofrecería un permiso que el servidor no concede.
- Los endpoints del cliente no dependen de esta regla: se autorizan por
  titularidad del `Customer`.

## S2 - Un cliente no recibe alcance interno

- `UserUpdateForm` rechaza asignar un nivel de módulo o una estación a un
  usuario con `Customer`, con un mensaje que nombra el alcance en conflicto.
- El rechazo vale por POST directo, sin pasar por el formulario renderizado.
- El formulario no ofrece niveles de módulo ni de estación para un destino que es
  cliente: los radios no existen y la card de permisos explica por qué.
- Un cliente conserva su acceso al portal: la regla prohíbe el alcance interno,
  no el `Customer`.

## S3 - Un trabajador con alcance no recibe `Customer`

- `CustomerCreateForUserView` rechaza crear el perfil de cliente a un usuario con
  algún `ModuleGrant` o `StationGrant` activo, o con grupo de módulo o estación.
- El mensaje indica el alcance que hay que revocar primero.
- El alta pública (`CustomerSignUpForm`) no cambia: crea un usuario nuevo, sin
  alcance.

## S4 - Apagar `is_staff` revoca el alcance

- Al guardar un usuario con `is_staff` apagado, sus grupos de módulo, su grupo de
  estación y sus `ModuleGrant`/`StationGrant` activos quedan revocados en la
  misma transacción.
- Los grupos que no son de módulo ni de estación se conservan.
- El formulario advierte, antes de guardar, qué alcance se va a perder.

## S5 - El formulario de edición muestra el alcance según el estado

- Las cards «Permisos por Módulo» y «Estación» se muestran solo con `is_staff`
  encendido, y se ocultan al apagarlo sin recargar.
- Con `is_staff` apagado, el formulario no envía niveles de módulo ni estación:
  el guardado no depende de que el navegador oculte los radios.
- Un actor que no es superusuario no ve el switch de staff y no puede cambiar el
  estado del alcance a través de él.

## S6 - El cliente ve sus certificados

- El dashboard del cliente lista sus certificados activos con fecha, servicio y
  enlace al PDF.
- El enlace descarga el PDF por titularidad, sin exigir
  `commercial.view_certificate`.
- Un cliente sin certificados ve el estado vacío, no un error.

## S7 - Presentación del formulario de usuario

- Las cards del formulario de edición usan dos columnas donde el contenido lo
  permite y ancho completo en la card de permisos; dos cards de la misma fila
  quedan de la misma altura.
- La card «Permisos por Módulo» reparte los módulos en dos columnas desde `xl`, y
  en una sola cuando el actor administra un único módulo. Cada módulo se presenta
  en un recuadro propio, con el mismo tratamiento que los tiles de estado.
- La card «Cliente del portal» informa el estado comercial de todo destino con
  `Customer`, aunque quien edite no sea superusuario: sin ella el formulario
  queda sin sección de permisos y sin explicación. Crear el perfil y abrir el
  cliente siguen siendo acciones del superusuario.
- Con un destino cliente, la card de permisos dice que un cliente no tiene
  módulos y que hay que revocar el perfil antes de darle alcance.
- `form_card.html` mantiene su comportamiento actual para los formularios que no
  declaran columnas.
- `templates/includes/dashboard/cliente_suscripciones.html`, sin ningún
  `{% include %}`, se elimina.

## S8 - El cliente desactivado conserva el historial y no solicita servicios

- Un usuario con `Customer.record_active=False` sigue viendo sus suscripciones,
  facturas y certificados: la baja es comercial, no un borrado de acceso.
- Ese mismo usuario no puede crear una suscripción nueva: `ServiceDetailView`
  responde con un error que nombra la baja y no guarda nada.
- El checkout por POST directo se rechaza igual que el formulario: la
  suscripción no se crea.

## S9 - El alcance delegado sigue funcionando

- Un manager con alcance sobre un módulo administra a un trabajador con
  `is_staff=True` que comparte ese alcance: `is_staff` deja de proteger del
  manager delegado.
- Solo el superusuario queda fuera del alcance de cualquier manager.
- Un usuario no puede administrarse a sí mismo.

## S10 - El manager no cambia identidades ni borra trabajadores

- Cambiar el correo de un usuario habilita el restablecimiento público de
  contraseña: sobre una cuenta con alcance interno solo lo hace el superusuario,
  aunque el actor cubra todo el alcance del destino.
- Borrar una cuenta con alcance interno también queda solo para el superusuario:
  borrar no administra alcance y deja el registro sin la autoría de lo que hizo.
- Un manager con alcance completo sigue administrando los niveles de su módulo,
  los roles de su estación e `is_active`.
- El formulario deshabilita el correo y lo reafirma en `clean()`: el POST directo
  no lo cambia.
- Una cuenta sin alcance interno —un cliente, o un alta recién creada— la sigue
  administrando quien la creó.

## S11 - Verificación

- `check`, suite completa, `ruff`, `djlint` y `makemigrations --check --dry-run`
  en verde.
- Cada requisito de S1 a S10 tiene un test que falla si la regla se retira.
