"""`is_staff` es la compuerta del alcance interno (050).

Un cliente del portal no es un trabajador del centro: no recibe módulos ni
estación. Y quien deja de ser staff pierde el alcance que tenía, porque un
alcance que revive solo al volver a encender el switch nunca se revisa.
"""

from io import StringIO

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.commercial.models import Customer
from apps.commercial.tests.factories import natural_customer
from apps.meteo.models import Station
from apps.meteo.station_roles import ROLE_OBSERVER
from apps.meteo.station_roles import group_name as station_group_name
from apps.user_auth import scopes
from apps.user_auth.models import ModuleGrant, StationGrant
from apps.user_auth.roles import group_name

PASSWORD = 'ComplexPass123!'  # pragma: allowlist secret


def _user(username, **kwargs):
    data = {
        'first_name': 'Test',
        'last_name': 'User',
        'email': f'{username}@example.com',
    }
    data.update(kwargs)
    return User.objects.create_user(username, **data)


def _role(module, level):
    return Group.objects.get(name=group_name(module, level))


def _station(number=78350):
    return Station.objects.get_or_create(
        number=number,
        defaults={
            'name': f'Estacion {number}',
            'latitude': 21.0,
            'longitude': -77.0,
        },
    )[0]


class StaffGateTests(TestCase):
    """S1: sin `is_staff` no hay permiso de módulo ni de estación."""

    @classmethod
    def setUpTestData(cls):
        call_command('create_role_groups', stdout=StringIO())
        cls.station = _station()

    def test_group_does_not_grant_without_staff(self):
        user = _user('sin-staff')
        user.groups.add(_role('Comercial', 'Ver'))

        fresh = User.objects.get(pk=user.pk)
        self.assertFalse(fresh.has_perm('commercial.view_customer'))
        self.assertNotIn('commercial.view_customer', fresh.get_all_permissions())

    def test_grant_does_not_grant_without_staff(self):
        user = _user('grant-sin-staff')
        ModuleGrant.objects.create(grantee=user, module='Comercial', level='Gestionar')

        self.assertFalse(User.objects.get(pk=user.pk).has_perm('commercial.delete_customer'))

    def test_station_role_does_not_grant_without_staff(self):
        user = _user('estacion-sin-staff')
        user.groups.add(
            Group.objects.get(name=station_group_name(self.station.number, ROLE_OBSERVER))
        )

        self.assertFalse(User.objects.get(pk=user.pk).has_perm('meteo.view_observation'))

    def test_staff_group_does_grant(self):
        user = _user('con-staff', is_staff=True)
        user.groups.add(_role('Comercial', 'Ver'))

        self.assertTrue(User.objects.get(pk=user.pk).has_perm('commercial.view_customer'))

    def test_staff_without_scope_gets_nothing(self):
        user = _user('staff-sin-alcance', is_staff=True)

        self.assertFalse(User.objects.get(pk=user.pk).has_perm('commercial.view_customer'))

    def test_enabling_staff_returns_the_stored_scope(self):
        user = _user('vuelve')
        user.groups.add(_role('Comercial', 'Ver'))
        self.assertFalse(User.objects.get(pk=user.pk).has_perm('commercial.view_customer'))

        user.is_staff = True
        user.save()

        self.assertTrue(User.objects.get(pk=user.pk).has_perm('commercial.view_customer'))

    def test_non_staff_is_denied_on_panel_list(self):
        user = _user('lista-sin-staff')
        user.groups.add(_role('Comercial', 'Ver'))
        self.client.force_login(user)

        response = self.client.get(reverse('commercial:cliente_list'))

        self.assertEqual(response.status_code, 403)

    def test_staff_reaches_panel_list(self):
        user = _user('lista-con-staff', is_staff=True)
        user.groups.add(_role('Comercial', 'Ver'))
        self.client.force_login(user)

        response = self.client.get(reverse('commercial:cliente_list'))

        self.assertEqual(response.status_code, 200)


class StaffRevocationTests(TestCase):
    """S4: apagar `is_staff` revoca el alcance en la misma transacción."""

    @classmethod
    def setUpTestData(cls):
        call_command('create_role_groups', stdout=StringIO())
        cls.station = _station()

    def setUp(self):
        self.root = User.objects.create_superuser(
            'root', 'root@example.com', PASSWORD, first_name='Root', last_name='User'
        )
        self.client.force_login(self.root)

    def _update_url(self, user):
        return reverse('user_auth:user_update', args=[user.profile.uuid])

    def _post(self, user, **extra):
        data = {
            'username': user.username,
            'email': user.email,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'is_active': 'on',
        }
        data.update(extra)
        return self.client.post(self._update_url(user), data)

    def _worker_with_scope(self, username='trabajador'):
        user = _user(username, is_staff=True)
        user.groups.add(_role('Comercial', 'Editar'))
        user.groups.add(
            Group.objects.get(name=station_group_name(self.station.number, ROLE_OBSERVER))
        )
        user.groups.add(Group.objects.get_or_create(name='Equipo')[0])
        ModuleGrant.objects.create(grantee=user, module='Comercial', level='Editar')
        StationGrant.objects.create(
            grantee=user, station=self.station, role=ROLE_OBSERVER, granted_by=self.root
        )
        return user

    def test_turning_staff_off_revokes_scope(self):
        user = self._worker_with_scope()

        # El navegador oculta las cards pero los radios marcados se envían
        # igual: la revocación no puede depender de que no lleguen.
        response = self._post(
            user,
            module_Comercial=str(_role('Comercial', 'Editar').pk),
            station=str(self.station.pk),
            station_role=ROLE_OBSERVER,
        )

        self.assertEqual(response.status_code, 302)
        fresh = User.objects.get(pk=user.pk)
        self.assertFalse(fresh.is_staff)
        names = set(fresh.groups.values_list('name', flat=True))
        self.assertEqual(names, {'Equipo'})
        self.assertFalse(
            ModuleGrant.objects.filter(grantee=fresh, revoked_at__isnull=True).exists()
        )
        self.assertFalse(
            StationGrant.objects.filter(grantee=fresh, revoked_at__isnull=True).exists()
        )

    def test_revoke_warning_names_grant_only_scope(self):
        # Un trabajador con sólo grant (sin la membresía vieja) también pierde
        # acceso al apagar staff: el aviso no puede quedar vacío.
        user = _user('solo-grant', is_staff=True)
        ModuleGrant.objects.create(grantee=user, module='Comercial', level='Ver')

        response = self.client.get(self._update_url(user))

        self.assertContains(response, 'Al guardar sin Staff se revoca')
        self.assertContains(response, group_name('Comercial', 'Ver'))

    def test_keeping_staff_keeps_scope(self):
        user = self._worker_with_scope('trabajador-2')

        self._post(
            user,
            is_staff='on',
            module_Comercial=str(_role('Comercial', 'Editar').pk),
            station=str(self.station.pk),
            station_role=ROLE_OBSERVER,
        )

        fresh = User.objects.get(pk=user.pk)
        self.assertTrue(fresh.is_staff)
        names = set(fresh.groups.values_list('name', flat=True))
        self.assertIn(group_name('Comercial', 'Editar'), names)


class ScopeImpliesStaffTests(TestCase):
    """S1: asignar alcance enciende `is_staff`, o el permiso no se proyecta."""

    @classmethod
    def setUpTestData(cls):
        call_command('create_role_groups', stdout=StringIO())

    def setUp(self):
        self.manager = _user('manager-scope', is_staff=True)
        self.manager.groups.add(_role('Comercial', 'Gestionar'))
        self.client.force_login(self.manager)

    def test_manager_assigning_a_module_turns_staff_on(self):
        # Un usuario sin alcance que el manager creó: el alta deja las
        # credenciales y los permisos para este paso.
        target = _user('futuro-trabajador')
        target.profile.created_by = self.manager
        target.profile.save(update_fields=['created_by'])

        response = self.client.post(
            reverse('user_auth:user_update', args=[target.profile.uuid]),
            {
                'username': target.username,
                'email': target.email,
                'first_name': target.first_name,
                'last_name': target.last_name,
                'is_active': 'on',
                'module_Comercial': str(_role('Comercial', 'Gestionar').pk),
            },
        )

        self.assertEqual(response.status_code, 302)
        fresh = User.objects.get(pk=target.pk)
        self.assertTrue(fresh.is_staff)
        self.assertTrue(fresh.has_perm('commercial.view_customer'))

    def test_manager_editing_a_plain_user_does_not_make_him_staff(self):
        target = _user('sin-alcance')
        target.profile.created_by = self.manager
        target.profile.save(update_fields=['created_by'])

        response = self.client.post(
            reverse('user_auth:user_update', args=[target.profile.uuid]),
            {
                'username': target.username,
                'email': target.email,
                'first_name': target.first_name,
                'last_name': target.last_name,
                'is_active': 'on',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.get(pk=target.pk).is_staff)


class StaffGateCoversDelegationTests(TestCase):
    """S1: la compuerta cubre el alcance que se administra, no sólo `has_perm`.

    El backend niega los permisos de un usuario sin staff, pero las pantallas que
    deciden con `scopes` —listado de usuarios, alta, jefatura de estación— leen
    los mismos grupos. Si esa lectura no pasa por la compuerta, la UI ofrece un
    poder que el backend no concede y el guardado lo enciende.
    """

    @classmethod
    def setUpTestData(cls):
        call_command('create_role_groups', stdout=StringIO())

    def _ghost_manager(self):
        user = _user('manager-sin-staff')
        user.groups.add(_role('Comercial', 'Gestionar'))
        return User.objects.get(pk=user.pk)

    def test_non_staff_manager_cannot_reach_the_user_admin(self):
        ghost = self._ghost_manager()
        self.client.force_login(ghost)

        self.assertFalse(scopes.can_create_users(ghost))
        self.assertFalse(scopes.is_user_viewer(ghost))
        self.assertEqual(self.client.get(reverse('user_auth:users_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('user_auth:user_create')).status_code, 403)

    def test_non_staff_manager_cannot_mint_a_staff_account(self):
        ghost = self._ghost_manager()
        puppet = _user('titere')
        puppet.profile.created_by = ghost
        puppet.profile.save(update_fields=['created_by'])
        self.client.force_login(ghost)

        self.client.post(
            reverse('user_auth:user_update', args=[puppet.profile.uuid]),
            {
                'username': puppet.username,
                'email': puppet.email,
                'first_name': puppet.first_name,
                'last_name': puppet.last_name,
                'is_active': 'on',
                'module_Comercial': str(_role('Comercial', 'Gestionar').pk),
            },
        )

        fresh = User.objects.get(pk=puppet.pk)
        self.assertFalse(fresh.is_staff)
        self.assertFalse(fresh.has_perm('commercial.view_customer'))


class ClientIsNotStaffTests(TestCase):
    """S2 y S3: la exclusión vale en los dos sentidos y por POST directo."""

    @classmethod
    def setUpTestData(cls):
        call_command('create_role_groups', stdout=StringIO())
        cls.station = _station()

    def setUp(self):
        self.root = User.objects.create_superuser(
            'root', 'root@example.com', PASSWORD, first_name='Root', last_name='User'
        )
        self.client.force_login(self.root)

    def _update_url(self, user):
        return reverse('user_auth:user_update', args=[user.profile.uuid])

    def _post_update(self, user, **extra):
        data = {
            'username': user.username,
            'email': user.email,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'is_active': 'on',
        }
        data.update(extra)
        return self.client.post(self._update_url(user), data)

    def test_client_cannot_receive_module_level(self):
        customer = natural_customer()

        response = self._post_update(
            customer.user, **{'module_Comercial': str(_role('Comercial', 'Gestionar').pk)}
        )

        self.assertEqual(response.status_code, 200)
        fresh = User.objects.get(pk=customer.user.pk)
        self.assertEqual(fresh.groups.count(), 0)
        self.assertFalse(
            ModuleGrant.objects.filter(grantee=fresh, revoked_at__isnull=True).exists()
        )
        errors = response.context['form'].errors['__all__']
        self.assertIn('no puede tener alcance interno', errors[0])

    def test_client_cannot_receive_station(self):
        customer = natural_customer(username='cliente-estacion')

        response = self._post_update(
            customer.user, station=str(self.station.pk), station_role=ROLE_OBSERVER
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            StationGrant.objects.filter(grantee=customer.user, revoked_at__isnull=True).exists()
        )

    def test_client_plain_edit_is_allowed(self):
        customer = natural_customer(username='cliente-normal')

        response = self._post_update(customer.user, first_name='Cambiado')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(User.objects.get(pk=customer.user.pk).first_name, 'Cambiado')

    def test_client_does_not_see_scope_cards(self):
        customer = natural_customer(username='cliente-form')

        response = self.client.get(self._update_url(customer.user))

        form = response.context['form']
        self.assertTrue(form.client_blocks_scope)
        self.assertEqual(form.module_sections, [])

    def test_cannot_create_customer_for_user_with_scope(self):
        worker = _user('trabajador-con-alcance', is_staff=True)
        worker.groups.add(_role('Comercial', 'Editar'))

        response = self.client.get(
            reverse('commercial:cliente_create_for_user', args=[worker.profile.uuid])
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Customer.objects.filter(user=worker).exists())

    def test_can_create_customer_after_revoking_scope(self):
        worker = _user('trabajador-sin-alcance', is_staff=True)
        worker.groups.add(_role('Comercial', 'Editar'))

        self._post_update(worker)
        response = self.client.get(
            reverse('commercial:cliente_create_for_user', args=[worker.profile.uuid])
        )

        self.assertEqual(response.status_code, 200)
