"""Admin de usuarios acotado por módulo y por estación (fase 2 de 048)."""

from io import StringIO

from django.contrib.auth.models import Group, Permission, User
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.core.context_processors import menu_notifications
from apps.meteo.models import Station
from apps.meteo.station_roles import (
    ROLE_CHIEF,
    ROLE_OBSERVER,
    ROLE_REVIEWER,
)
from apps.meteo.station_roles import (
    group_name as station_group_name,
)
from apps.user_auth import scopes
from apps.user_auth.roles import group_name

PASSWORD = 'ComplexPass123!'  # pragma: allowlist secret


def _make_user(username, **kwargs):
    data = {
        'first_name': 'Test',
        'last_name': 'User',
        'email': f'{username}@example.com',
    }
    data.update(kwargs)
    return User.objects.create_user(username, **data)


def _role_group(module, level):
    return Group.objects.get(name=group_name(module, level))


def _station_group(number, role):
    group, _ = Group.objects.get_or_create(name=station_group_name(number, role))
    return group


def _station(number):
    return Station.objects.create(
        name=f'Estacion {number}',
        number=number,
        latitude=21.0,
        longitude=-77.0,
    )


class ScopedAdminTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('create_role_groups', stdout=StringIO())
        cls.station_a = _station(12345)
        cls.station_b = _station(54321)

    def login(self, user):
        self.client.force_login(user)

    def update_url(self, user):
        return reverse('user_auth:user_update', args=[user.profile.uuid])

    def delete_url(self, user):
        return reverse('user_auth:user_delete', args=[user.profile.uuid])

    def update_data(self, user, groups=(), **extra):
        data = {
            'username': user.username,
            'email': user.email,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'is_active': 'on',
            'groups': [group.pk for group in groups],
        }
        data.update(extra)
        return data


class ModuleManagerAdminTests(ScopedAdminTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.manager = _make_user('manager')
        cls.manager.groups.add(_role_group('Comercial', 'Gestionar'))
        cls.commercial = _make_user('commercial')
        cls.commercial.groups.add(_role_group('Comercial', 'Ver'))
        cls.meteo = _make_user('meteo')
        cls.meteo.groups.add(_role_group('Meteorologia', 'Ver'))
        cls.mixed = _make_user('mixed')
        cls.mixed.groups.add(_role_group('Comercial', 'Ver'), _station_group(12345, ROLE_OBSERVER))
        cls.superuser = User.objects.create_superuser('root', 'root@example.com', PASSWORD)

    def test_list_shows_only_users_in_his_scope(self):
        self.login(self.manager)
        response = self.client.get(reverse('user_auth:users_list'))

        self.assertEqual(response.status_code, 200)
        by_name = {user.username: user for user in response.context['objects']}
        self.assertIn('commercial', by_name)
        self.assertIn('mixed', by_name)
        self.assertNotIn('meteo', by_name)
        self.assertNotIn('root', by_name)
        # `out_of_scope` es lo que la plantilla usa para no ofrecer el borrado.
        self.assertEqual(by_name['commercial'].out_of_scope, 0)
        self.assertEqual(by_name['mixed'].out_of_scope, 1)

    def test_can_open_in_scope_user(self):
        self.login(self.manager)
        response = self.client.get(self.update_url(self.commercial))
        self.assertEqual(response.status_code, 200)

    def test_cannot_open_out_of_scope_user(self):
        self.login(self.manager)
        response = self.client.get(self.update_url(self.meteo))
        self.assertEqual(response.status_code, 403)

    def test_cannot_open_superuser(self):
        self.login(self.manager)
        response = self.client.get(self.update_url(self.superuser))
        self.assertEqual(response.status_code, 403)

    def test_cannot_edit_himself(self):
        self.login(self.manager)
        response = self.client.get(self.update_url(self.manager))
        self.assertEqual(response.status_code, 403)

    def test_can_grant_any_level_of_his_module(self):
        self.login(self.manager)
        target_group = _role_group('Comercial', 'Gestionar')
        response = self.client.post(
            self.update_url(self.commercial),
            self.update_data(self.commercial, groups=[target_group]),
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(self.commercial.groups.filter(pk=target_group.pk).exists())

    def test_cannot_grant_other_module(self):
        self.login(self.manager)
        other = _role_group('Meteorologia', 'Ver')
        response = self.client.post(
            self.update_url(self.commercial),
            self.update_data(self.commercial, groups=[other]),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.commercial.groups.filter(pk=other.pk).exists())

    def test_partial_manager_cannot_change_email_or_drop_out_of_scope_groups(self):
        self.login(self.manager)
        station = _station_group(12345, ROLE_OBSERVER)
        response = self.client.post(
            self.update_url(self.mixed),
            self.update_data(self.mixed, groups=[], email='attacker@example.com'),
        )

        self.assertEqual(response.status_code, 302)
        self.mixed.refresh_from_db()
        self.assertEqual(self.mixed.email, 'mixed@example.com')
        self.assertTrue(self.mixed.groups.filter(pk=station.pk).exists())
        self.assertFalse(self.mixed.groups.filter(name=group_name('Comercial', 'Ver')).exists())

    def test_partial_manager_cannot_deactivate_out_of_scope_user(self):
        self.login(self.manager)
        data = self.update_data(self.mixed, groups=[])
        data.pop('is_active')
        response = self.client.post(self.update_url(self.mixed), data)

        self.assertEqual(response.status_code, 302)
        self.mixed.refresh_from_db()
        self.assertTrue(self.mixed.is_active)

    def test_non_scope_group_does_not_block_deletion(self):
        clientes, _ = Group.objects.get_or_create(name='Clientes')
        target = _make_user('customeruser')
        target.groups.add(_role_group('Comercial', 'Ver'), clientes)
        self.login(self.manager)

        response = self.client.get(reverse('user_auth:users_list'))
        by_name = {user.username: user for user in response.context['objects']}
        self.assertEqual(by_name['customeruser'].out_of_scope, 0)

        delete_response = self.client.post(self.delete_url(target))
        self.assertEqual(delete_response.status_code, 302)
        self.assertFalse(User.objects.filter(pk=target.pk).exists())

    def test_cannot_delete_out_of_scope_user(self):
        self.login(self.manager)

        self.assertEqual(self.client.post(self.delete_url(self.meteo)).status_code, 403)
        self.assertEqual(self.client.post(self.delete_url(self.mixed)).status_code, 403)
        self.assertTrue(User.objects.filter(pk=self.meteo.pk).exists())
        self.assertTrue(User.objects.filter(pk=self.mixed.pk).exists())

    def test_can_delete_in_scope_user(self):
        target = _make_user('deletable')
        target.groups.add(_role_group('Comercial', 'Ver'))
        self.login(self.manager)

        response = self.client.post(self.delete_url(target))

        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(pk=target.pk).exists())

    def test_create_is_credentials_only_and_records_the_creator(self):
        self.login(self.manager)
        response = self.client.post(
            reverse('user_auth:user_create'),
            {
                'username': 'newcommercial',
                'password1': PASSWORD,
                'password2': PASSWORD,
                # El alta no acepta permisos: se asignan en el paso de edición.
                'groups': [_role_group('Comercial', 'Ver').pk],
            },
        )

        self.assertEqual(response.status_code, 302)
        created = User.objects.get(username='newcommercial')
        self.assertEqual(created.profile.created_by, self.manager)
        self.assertFalse(created.groups.exists())
        self.assertRedirects(
            response,
            reverse('user_auth:user_update', args=[created.profile.uuid]),
            fetch_redirect_response=False,
        )

    def test_creator_can_finish_the_new_user_without_scope(self):
        created = _make_user('pending')
        created.profile.created_by = self.manager
        created.profile.save(update_fields=['created_by'])
        self.login(self.manager)

        response = self.client.get(self.update_url(created))
        self.assertEqual(response.status_code, 200)

        target_group = _role_group('Comercial', 'Ver')
        response = self.client.post(
            self.update_url(created),
            self.update_data(created, groups=[target_group]),
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(created.groups.filter(pk=target_group.pk).exists())


class StationChiefAdminTests(ScopedAdminTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.chief = _make_user('chief')
        cls.chief.groups.add(_station_group(12345, ROLE_CHIEF))
        cls.observer = _make_user('observer')
        cls.observer.groups.add(_station_group(12345, ROLE_OBSERVER))
        cls.other = _make_user('other')
        cls.other.groups.add(_station_group(54321, ROLE_OBSERVER))

    def test_list_shows_only_his_station(self):
        self.login(self.chief)
        response = self.client.get(reverse('user_auth:users_list'))

        usernames = {user.username for user in response.context['objects']}
        self.assertIn('observer', usernames)
        self.assertNotIn('other', usernames)

    def test_cannot_open_other_station(self):
        self.login(self.chief)
        self.assertEqual(self.client.get(self.update_url(self.observer)).status_code, 200)
        self.assertEqual(self.client.get(self.update_url(self.other)).status_code, 403)

    def test_cannot_grant_chief_role(self):
        self.login(self.chief)
        response = self.client.post(
            self.update_url(self.observer),
            self.update_data(self.observer, station_role=ROLE_CHIEF),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            self.observer.groups.filter(pk=_station_group(12345, ROLE_OBSERVER).pk).exists()
        )
        self.assertFalse(
            self.observer.groups.filter(pk=_station_group(12345, ROLE_CHIEF).pk).exists()
        )

    def test_can_change_role_inside_his_station(self):
        self.login(self.chief)
        response = self.client.post(
            self.update_url(self.observer),
            self.update_data(self.observer, station_role=ROLE_REVIEWER),
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            self.observer.groups.filter(pk=_station_group(12345, ROLE_REVIEWER).pk).exists()
        )
        self.assertFalse(
            self.observer.groups.filter(pk=_station_group(12345, ROLE_OBSERVER).pk).exists()
        )
        self.assertEqual(
            scopes.station_grants(self.observer),
            {12345: {ROLE_REVIEWER}},
        )

    def test_chief_cannot_move_a_member_to_another_station(self):
        self.login(self.chief)
        response = self.client.post(
            self.update_url(self.observer),
            self.update_data(
                self.observer,
                station=self.station_b.pk,
                station_role=ROLE_OBSERVER,
            ),
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(scopes.station_grants(self.observer), {12345: {ROLE_OBSERVER}})

    def test_cannot_assign_a_station_outside_his_scope(self):
        pending = _make_user('pendingstation')
        pending.profile.created_by = self.chief
        pending.profile.save(update_fields=['created_by'])
        self.login(self.chief)

        response = self.client.post(
            self.update_url(pending),
            self.update_data(
                pending,
                station=self.station_b.pk,
                station_role=ROLE_OBSERVER,
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(scopes.station_grants(pending), {})


class GlobalViewerTests(ScopedAdminTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.viewer = _make_user('viewer')
        cls.viewer.groups.add(_role_group('Usuarios', 'Ver'))
        cls.meteo = _make_user('meteo')
        cls.meteo.groups.add(_role_group('Meteorologia', 'Ver'))

    def test_viewer_sees_every_user(self):
        self.login(self.viewer)
        response = self.client.get(reverse('user_auth:users_list'))

        usernames = {user.username for user in response.context['objects']}
        self.assertIn('meteo', usernames)

    def test_viewer_cannot_edit(self):
        self.login(self.viewer)
        response = self.client.get(self.update_url(self.meteo))
        self.assertEqual(response.status_code, 403)

    def test_viewer_sees_no_delete_button(self):
        self.login(self.viewer)
        response = self.client.get(reverse('user_auth:users_list'))
        # El JS del modal menciona `.action-btn`, así que se busca el atributo
        # que solo lleva el botón de borrado.
        self.assertNotContains(response, 'data-uuid="')


class AdminPasswordChangeTests(ScopedAdminTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.superuser = User.objects.create_superuser(
            'root', 'root@example.com', PASSWORD, first_name='Root', last_name='User'
        )
        cls.user_admin = _make_user('useradmin')
        cls.user_admin.user_permissions.add(
            Permission.objects.get(
                codename='change_user', content_type=ContentType.objects.get_for_model(User)
            )
        )
        cls.manager = _make_user('manager')
        cls.manager.groups.add(_role_group('Comercial', 'Gestionar'))

    def test_superuser_can_change_password(self):
        self.login(self.superuser)
        response = self.client.get(
            reverse('user_auth:admin_password_change', args=[self.user_admin.profile.uuid])
        )
        self.assertEqual(response.status_code, 200)

    def test_trusted_admin_cannot_change_password(self):
        self.login(self.user_admin)
        response = self.client.get(
            reverse('user_auth:admin_password_change', args=[self.manager.profile.uuid])
        )
        self.assertEqual(response.status_code, 403)

    def test_delegated_manager_cannot_change_password(self):
        self.login(self.manager)
        response = self.client.get(
            reverse('user_auth:admin_password_change', args=[self.user_admin.profile.uuid])
        )
        self.assertEqual(response.status_code, 403)


class MenuGatingTests(ScopedAdminTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.manager = _make_user('manager')
        cls.manager.groups.add(_role_group('Comercial', 'Gestionar'))
        cls.plain = _make_user('plain')

    def _context(self, user):
        request = RequestFactory().get('/')
        request.user = user
        return menu_notifications(request)

    def test_delegated_manager_sees_users_entry(self):
        self.assertTrue(self._context(self.manager)['can_manage_users'])

    def test_plain_user_does_not_see_users_entry(self):
        self.assertFalse(self._context(self.plain)['can_manage_users'])
