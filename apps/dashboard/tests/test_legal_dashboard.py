from datetime import timedelta

from django.contrib.auth.models import Group, User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.models import DataSubjectRequest, PublicInformationRequest, SiteConfiguration
from apps.legal.models import Contract


def grant(model, user, codename):
    ct = ContentType.objects.get_for_model(model)
    user.user_permissions.add(ct.permission_set.get(codename=codename))


class LegalDashboardAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        SiteConfiguration.objects.get_or_create(defaults={'maintenance_mode': False})
        cls.user = User.objects.create_user(
            'legal_dash', 'legal@example.com', 'pass', first_name='L', last_name='D'
        )
        cls.staff = User.objects.create_user(
            'legal_staff', 'staff@example.com', 'pass', is_staff=True, first_name='S', last_name='T'
        )

    def test_requires_login(self):
        response = self.client.get(reverse('dashboard:legal'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)

    def test_staff_without_perm_denied(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse('dashboard:legal'))
        self.assertEqual(response.status_code, 403)

    def test_legal_view_perm_can_access(self):
        grant(Contract, self.user, 'view_contract')
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)
        response = self.client.get(reverse('dashboard:legal'))
        self.assertEqual(response.status_code, 200)

    def test_core_legal_view_perm_can_access(self):
        grant(DataSubjectRequest, self.user, 'view_datasubjectrequest')
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.client.force_login(self.user)
        response = self.client.get(reverse('dashboard:legal'))
        self.assertEqual(response.status_code, 200)

    def test_client_group_denied_even_with_perm(self):
        group, _ = Group.objects.get_or_create(name='Clientes')
        self.user.groups.add(group)
        grant(Contract, self.user, 'view_contract')
        self.client.force_login(self.user)
        response = self.client.get(reverse('dashboard:legal'))
        self.assertEqual(response.status_code, 403)

    def test_superuser_can_access(self):
        admin = User.objects.create_superuser(
            'legal_admin', 'admin@example.com', 'pass', first_name='A', last_name='D'
        )
        self.client.force_login(admin)
        response = self.client.get(reverse('dashboard:legal'))
        self.assertEqual(response.status_code, 200)


class LegalDashboardContextTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        SiteConfiguration.objects.get_or_create(defaults={'maintenance_mode': False})
        cls.admin = User.objects.create_superuser(
            'legal_ctx', 'ctx@example.com', 'pass', first_name='A', last_name='D'
        )
        from apps.commercial.tests.factories import make_user, natural_customer

        cls.customer = natural_customer(
            make_user('legalcust'), address='Addr', phone='12345678', account='1234567890123456'
        )
        today = timezone.localdate()
        # Vigente con holgura.
        Contract.objects.create(
            customer=cls.customer,
            number='L-001',
            start_date=today - timedelta(days=10),
            validity_years=1,
        )
        # Vigente que vence dentro de los próximos 30 días.
        Contract.objects.create(
            customer=cls.customer,
            number='L-003',
            start_date=today - timedelta(days=345),
            validity_years=1,
        )
        # Vencido.
        Contract.objects.create(
            customer=cls.customer,
            number='L-002',
            start_date=today - timedelta(days=400),
            validity_years=1,
        )
        # Desactivado: no cuenta en ninguna métrica.
        Contract.objects.create(
            customer=cls.customer,
            number='L-004',
            start_date=today - timedelta(days=10),
            validity_years=1,
            record_active=False,
        )
        DataSubjectRequest.objects.create(
            request_type=DataSubjectRequest.RequestType.ACCESO,
            subject_email='a@b.c',
            subject_name='Ana',
            description='x',
            status=DataSubjectRequest.Status.PENDIENTE,
        )
        DataSubjectRequest.objects.create(
            request_type=DataSubjectRequest.RequestType.OPOSICION,
            subject_email='c@d.e',
            subject_name='Carla',
            description='z',
            status=DataSubjectRequest.Status.COMPLETADA,
        )
        PublicInformationRequest.objects.create(
            subject_name='Bob',
            subject_email='b@c.d',
            description='y',
            status=PublicInformationRequest.Status.EN_PROCESO,
        )

    def test_context_counts(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('dashboard:legal'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['active_contracts'], 2)
        self.assertEqual(response.context['expiring_contracts'], 1)
        self.assertEqual(response.context['expired_contracts'], 1)
        self.assertEqual(response.context['pending_dsar'], 1)
        self.assertEqual(response.context['pending_pir'], 1)
        self.assertContains(response, 'Resumen Legal')

    def test_next_expiring_orders_and_skips_inactive(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('dashboard:legal'))
        items = response.context['next_expiring']
        self.assertEqual([item['contract'].number for item in items], ['L-003', 'L-001'])
        self.assertEqual(
            items[0]['days_left'],
            (items[0]['end_date'] - timezone.localdate()).days,
        )
        self.assertLess(items[0]['days_left'], items[1]['days_left'])

    def test_next_expiring_limited_to_five(self):
        today = timezone.localdate()
        for index in range(6):
            Contract.objects.create(
                customer=self.customer,
                number=f'L-1{index:02d}',
                start_date=today - timedelta(days=20),
                validity_years=5,
            )
        self.client.force_login(self.admin)
        response = self.client.get(reverse('dashboard:legal'))
        self.assertEqual(len(response.context['next_expiring']), 5)

    def test_recent_requests_list_only_pending(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('dashboard:legal'))
        subjects = [r.subject_name for r in response.context['recent_dsar']]
        self.assertEqual(subjects, ['Ana'])
        self.assertEqual([r.subject_name for r in response.context['recent_pir']], ['Bob'])

    def test_empty_state_when_no_requests(self):
        DataSubjectRequest.objects.all().delete()
        PublicInformationRequest.objects.all().delete()
        self.client.force_login(self.admin)
        response = self.client.get(reverse('dashboard:legal'))
        self.assertContains(response, 'No hay solicitudes ARCO/ARCOP pendientes.')
        self.assertContains(response, 'No hay solicitudes de información pública pendientes.')


class LegalDashboardHubTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        SiteConfiguration.objects.get_or_create(defaults={'maintenance_mode': False})

    def _legal_only_user(self):
        user = User.objects.create_user(
            'legal_hub', 'hub@example.com', 'pass', is_staff=True, first_name='H', last_name='U'
        )
        grant(Contract, user, 'view_contract')
        return user

    def test_hub_redirects_single_profile_to_legal(self):
        self.client.force_login(self._legal_only_user())
        response = self.client.get(reverse('dashboard:index'))
        self.assertRedirects(response, reverse('dashboard:legal'), fetch_redirect_response=False)

    def test_hub_shows_legal_card_for_legal_user(self):
        from apps.commercial.models import ServiceSubscription

        user = self._legal_only_user()
        # Un segundo perfil evita el redirect y muestra el hub con tarjetas.
        grant(ServiceSubscription, user, 'view_subscription')
        self.client.force_login(user)
        response = self.client.get(reverse('dashboard:index'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse('dashboard:legal'))
        self.assertContains(response, 'Legal')
