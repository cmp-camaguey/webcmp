# 050-separar-cliente-y-trabajador — tareas

## Fase 1 — Compuerta `is_staff`

- [x] 1.1 `apps/user_auth/backends.py`: `StaffModelBackend(ModelBackend)` sin
      permisos cuando `is_staff=False`; registrarlo en `AUTHENTICATION_BACKENDS`
      (rama con y sin LDAP).
- [x] 1.2 `GrantBackend.get_all_permissions`: misma guarda para grants.
- [x] 1.3 Tests: no-staff con grupo `Comercial - Ver` no obtiene
      `commercial.view_customer` y recibe `403` en `/commercial/clientes/`;
      no-staff con `ModuleGrant` tampoco; staff con el mismo grupo sí; el
      alcance guardado no se borra por consultar.
- [x] 1.4 `apps/user_auth/scopes.py`: `_out_of_reach` deja solo al superusuario;
      un manager administra a un colega staff de su módulo (test en
      `test_scopes.py`).
- [x] 1.5 `UserUpdateForm.save()`: asignar módulo o estación enciende
      `is_staff`, con test.
- [x] 1.6 `scopes.can_change_email`: sobre una cuenta con alcance interno el
      correo solo lo cambia el superusuario; el formulario deshabilita el campo
      y lo reafirma en `clean()`.
- [x] 1.7 `scopes.can_delete_user`: borrar una cuenta con alcance interno queda
      solo para el superusuario; el manager conserva niveles, estación e
      `is_active`.
- [x] 1.8 Tests: manager no cambia el correo ni borra a un trabajador de su
      alcance; sí lo desactiva; sí administra a un usuario sin alcance que creó;
      el superusuario hace las tres cosas.
- [x] 1.9 `scopes`: la compuerta cubre la proyección que usan las pantallas.
      `module_grants`/`station_grants` devuelven vacío sin `is_staff`;
      `stored_module_grants`/`stored_station_grants` leen lo guardado para el
      aviso de revocación, la auditoría de estaciones y la exclusión
      cliente ↔ alcance. `_covers_scope` e `is_managed_by_creator` miden contra lo
      guardado, para que un alcance dormido no parezca vacío.
- [x] 1.10 Tests: un usuario sin staff con `Comercial - Gestionar` no entra al
      listado ni al alta, no crea un usuario con módulo (el guardado no le
      enciende staff) y un jefe sin staff no lista ni edita su estación; el
      aviso de revocación nombra el alcance de un trabajador que sólo tiene
      grant.

## Fase 2 — Revocar al apagar `is_staff`

- [x] 2.1 `UserUpdateForm`: con `is_staff` apagado, `planned_groups()` excluye
      módulos y estación y `save()` revoca `ModuleGrant`/`StationGrant` activos.
- [x] 2.2 Test: apagar `is_staff` deja sin grupos de módulo, sin grupo de
      estación y sin grants activos, y conserva los grupos ajenos.

## Fase 3 — Exclusiones cliente ↔ alcance

- [x] 3.1 `UserUpdateForm.clean()`: rechaza alcance para un destino con
      `Customer`; `module_sections` y estación no se ofrecen para ese destino.
- [x] 3.2 `CustomerCreateForUserView.dispatch()`: rechaza el perfil de cliente
      para un usuario con alcance, nombrando lo que hay que revocar.
- [x] 3.3 Tests: POST de alcance a un cliente rechazado; POST de card de cliente
      a un usuario con alcance rechazado; superusuario puede revocar y después
      vincular.
- [x] 3.4 `ServiceDetailView`: un cliente con `record_active=False` conserva el
      historial pero no puede solicitar un servicio nuevo (`post` y
      `form_valid`), con test.

## Fase 4 — Presentación

- [x] 4.1 `form_card.html`: parámetro `card_col_class` (por defecto `col-12`) y
      `h-100` en la card, para que dos cards de la misma fila midan igual.
- [x] 4.2 `users/update.html`: dos columnas en las cards cortas; grilla de dos
      columnas en la card de módulos (una sola si el actor administra un único
      módulo); cada módulo en su recuadro; cards de alcance ocultas sin
      `is_staff`; card de cliente informativa para todo destino con `Customer` y
      acciones solo para superusuario; copy de la card de módulos cuando el
      destino es cliente; aviso de revocación.
- [x] 4.3 Dashboard del cliente: card «Mis certificados» con enlace al PDF.
- [x] 4.4 Borrar `templates/includes/dashboard/cliente_suscripciones.html`.
- [x] 4.5 Tests: cliente ve su certificado y descarga el PDF; cliente sin
      certificados ve el estado vacío.
- [x] 4.6 Test: un manager delegado ve la card de cliente sin acciones; un
      destino cliente no recibe radios de módulo y la card de módulos explica el
      motivo.

## Fase 5 — Verificación

- [x] 5.1 `python manage.py test apps.user_auth apps.commercial apps.dashboard apps.core apps.legal`
- [x] 5.2 `python manage.py test` completo.
- [x] 5.3 `check`, `ruff`, `djlint`, `makemigrations --check --dry-run`.
