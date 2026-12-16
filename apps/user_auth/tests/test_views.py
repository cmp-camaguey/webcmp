from unittest import mock

from django.contrib.auth.models import Group, Permission, User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.commercial.models import Customer
from apps.core.models import SiteConfiguration
from apps.user_auth.views.users import CustomerRegisterView


def _make_user(username, **kwargs):
    """Crea usuario con datos completos para evitar redirect del middleware."""
    data = {
        'first_name': 'Test',
        'last_name': 'User',
        'email': f'{username}@example.com',
    }
    data.update(kwargs)
    return User.objects.create_user(username, **data)


def disable_maintenance_mode():
    SiteConfiguration.objects.get_or_create(defaults={'maintenance_mode': False})


class UserListViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        disable_maintenance_mode()
        cls.superuser = User.objects.create_superuser(
            'admin', 'admin@example.com', 'password', first_name='Admin', last_name='User'
        )
        cls.user = _make_user('regular')
        cls.url = reverse('user_auth:users_list')

    def test_login_required(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertRedirects(response, f'/accounts/login/?next={self.url}')

    def test_superuser_can_access(self):
        self.client.force_login(self.superuser)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Listado de Usuarios')

    def test_user_with_permission_can_access(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        ct = ContentType.objects.get_for_model(User)
        perm = Permission.objects.get(codename='view_user', content_type=ct)
        self.user.user_permissions.add(perm)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)


class UserCreateViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        disable_maintenance_mode()
        cls.superuser = User.objects.create_superuser(
            'admin2', 'admin2@example.com', 'password', first_name='Admin', last_name='User'
        )
        cls.url = reverse('user_auth:user_create')

    def test_get_returns_200_for_superuser(self):
        self.client.force_login(self.superuser)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_post_creates_user_and_profile(self):
        self.client.force_login(self.superuser)
        data = {
            'username': 'newuser',
            'email': 'new@example.com',
            'password1': 'ComplexPass123!',
            'password2': 'ComplexPass123!',
            'first_name': 'New',
            'last_name': 'User',
        }
        self.client.post(self.url, data, follow=True)
        self.assertTrue(User.objects.filter(username='newuser').exists())
        user = User.objects.get(username='newuser')
        self.assertTrue(hasattr(user, 'profile'))


class UserDeleteViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        disable_maintenance_mode()
        cls.superuser = User.objects.create_superuser(
            'admin3', 'admin3@example.com', 'password', first_name='Admin', last_name='User'
        )
        cls.target = _make_user('todelete')

    def _url(self, uuid):
        return reverse('user_auth:user_delete', args=[uuid])

    def test_post_deletes_user(self):
        self.client.force_login(self.superuser)
        target_uuid = self.target.profile.uuid
        response = self.client.post(self._url(target_uuid), follow=True)
        self.assertFalse(User.objects.filter(username='todelete').exists())
        self.assertRedirects(response, reverse('user_auth:users_list'))


class GroupListViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        disable_maintenance_mode()
        cls.superuser = User.objects.create_superuser(
            'admin4', 'admin4@example.com', 'password', first_name='Admin', last_name='User'
        )
        cls.url = reverse('user_auth:groups_list')

    def test_superuser_can_access(self):
        self.client.force_login(self.superuser)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Listado de Grupos')

    def test_list_renders_edit_and_delete_buttons(self):
        group = Group.objects.create(name='Editores')
        self.assertTrue(hasattr(group, 'profile'))
        self.client.force_login(self.superuser)
        response = self.client.get(self.url)
        self.assertContains(response, f'/accounts/group/update/{group.profile.uuid}/')
        self.assertContains(
            response,
            f'data-uuid="{group.profile.uuid}"',
        )
        self.assertContains(response, 'action-btn')


class GroupCreateViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        disable_maintenance_mode()
        cls.superuser = User.objects.create_superuser(
            'admin5', 'admin5@example.com', 'password', first_name='Admin', last_name='User'
        )
        cls.url = reverse('user_auth:group_create')

    def test_post_creates_group_and_groupprofile(self):
        self.client.force_login(self.superuser)
        data = {'name': 'NewGroup'}
        self.client.post(self.url, data, follow=True)
        self.assertTrue(Group.objects.filter(name='NewGroup').exists())

    def test_create_page_renders_standard_form_actions(self):
        self.client.force_login(self.superuser)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Añadir Grupo')
        self.assertContains(response, 'ti-check')
        self.assertContains(response, 'Aceptar')
        self.assertContains(response, 'Cancelar')
        self.assertNotContains(response, 'Volver al listado')


class UserUpdateViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        disable_maintenance_mode()
        cls.superuser = User.objects.create_superuser(
            'admin7', 'admin7@example.com', 'password', first_name='Admin', last_name='User'
        )
        cls.target = _make_user('updatetarget')
        cls.url = reverse('user_auth:user_update', args=[cls.target.profile.uuid])

    def _post_update(self, **extra):
        data = {
            'username': self.target.username,
            'email': self.target.email,
            'first_name': self.target.first_name,
            'last_name': self.target.last_name,
        }
        data.update(extra)
        return self.client.post(self.url, data, follow=True)

    def test_superuser_can_toggle_staff_and_superuser(self):
        self.client.force_login(self.superuser)
        self._post_update(is_staff='on', is_superuser='on')
        self.target.refresh_from_db()
        self.assertTrue(self.target.is_staff)
        self.assertTrue(self.target.is_superuser)

    def test_non_superuser_cannot_escalate_to_staff_or_superuser(self):
        manager = _make_user('scopemanager')
        manager.groups.add(Group.objects.create(name='Comercial - Gestionar'))
        scoped = _make_user('scopedtarget')
        ver = Group.objects.create(name='Comercial - Ver')
        scoped.groups.add(ver)
        self.client.force_login(manager)
        url = reverse('user_auth:user_update', args=[scoped.profile.uuid])
        # Sin tocar el alcance: asignar un módulo sí enciende `is_staff` (050,
        # S1), porque el permiso no se proyecta sin él. Lo que se prueba acá es
        # que los checkboxes no sirven para escalar.
        self.client.post(
            url,
            {
                'username': scoped.username,
                'email': scoped.email,
                'first_name': scoped.first_name,
                'last_name': scoped.last_name,
                'is_active': 'on',
                'is_staff': 'on',
                'is_superuser': 'on',
            },
            follow=True,
        )
        scoped.refresh_from_db()
        self.assertFalse(scoped.is_staff)
        self.assertFalse(scoped.is_superuser)


class ProfileDetailViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = _make_user('profilest')
        cls.url = reverse('user_auth:profile_detail')

    def test_login_required(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertRedirects(response, f'/accounts/login/?next={self.url}')

    def test_authenticated_user_can_view_own_profile(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Perfil de Usuario')


class CustomerRegisterViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.url = reverse('user_auth:customer_register')

    def test_get_returns_200(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="identity_document"')

    def test_authenticated_user_gets_redirected(self):
        user = _make_user('loggedin')
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse('home:services_commercial_public'))

    @override_settings(
        AUTHENTICATION_BACKENDS=[
            'apps.user_auth.backends.StaffModelBackend',
            'django.contrib.auth.backends.AllowAllUsersModelBackend',
        ]
    )
    def test_register_with_multiple_backends_does_not_500(self):
        # Con >1 backend de autenticación, login() sin backend explícito lanza
        # ValueError en Django 5.2 (caso real: LDAP configurado en producción).
        class _FakeForm:
            def __init__(self, *args, **kwargs):
                pass

            def is_valid(self):
                return True

            def save(self):
                return _make_user('fakeclient')

        with mock.patch.object(CustomerRegisterView, 'form_class', _FakeForm):
            response = self.client.post(self.url, {})

        self.assertRedirects(response, reverse('home:services_commercial_public'))

    def _natural_payload(self, **overrides):
        data = {
            'username': 'naturalview',
            'email': 'naturalview@example.com',
            'password1': 'Complex123!',
            'password2': 'Complex123!',
            'first_name': 'Juan',
            'last_name': 'Pérez',
            'phone': '51234567',
            'client_type': Customer.ClientType.NATURAL,
            'identity_document': '80010112345',
            'company_name': '',
            'reeup': '',
            'nit': '',
            'account': '1234567890123456',
            'agency_bank': 'BPA',
            'address': 'Av. Principal 123',
            'accept_terms': 'on',
        }
        data.update(overrides)
        return data

    def test_register_natural_customer_saves_identity_document(self):
        response = self.client.post(self.url, self._natural_payload())
        self.assertRedirects(response, reverse('home:services_commercial_public'))
        customer = Customer.objects.get(user__username='naturalview')
        self.assertEqual(customer.identity_document, '80010112345')

    def test_register_natural_without_identity_document_shows_form_error(self):
        response = self.client.post(self.url, self._natural_payload(identity_document=''))
        self.assertEqual(response.status_code, 200)
        self.assertIn('identity_document', response.context['form'].errors)
