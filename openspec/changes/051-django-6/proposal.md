# 051 — Migrar a Django 6.1

Saltar de Django 5.2 a 6.1 sin romper comportamiento y adoptar las funciones
nuevas que reemplazan código propio. Rama `chore/051-django-6`, PR a `dev`.
Runner: `python manage.py test` (PostgreSQL, perfil de test).

## Motivación

El PR #362 de Dependabot solo cambia el pin. Un salto de mayor de Django no se
publica sin revisar las incompatibilidades de 6.0 y 6.1, los backends propios de
correo y el CSP, que en 6.0 pasa a ser nativo y hoy se resuelve con
`django-csp`.

## Alcance

- Pin de Django a 6.1.4 y lo que la resolución obligue a mover.
- CSP: decidir entre `django-csp` y el nativo de 6.0.
- Correo: revisar los backends propios contra la API moderna de email y las
  deprecaciones de `EMAIL_*` en 6.1.
- Documentación del requisito PostgreSQL 15+ que impone 6.1.
- Cierre del PR #362 como superseded.

## Fuera de alcance

Código nuevo que use fetch modes, template partials o el framework de tareas: se
adoptan cuando una feature los necesite, no como parte del salto.
