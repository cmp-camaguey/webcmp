from django.contrib.auth.models import User
from django.test import TestCase

from apps.commercial.models import (
    CUSTOMER_IDENTITY_TAKEN_ERROR,
    Customer,
)
from apps.commercial.tests.factories import natural_customer
from apps.user_auth.forms.users import CustomerSignUpForm, UserForm, UserUpdateForm


class UserFormTests(TestCase):
    def test_valid_data_creates_user(self):
        form = UserForm(
            data={
                'username': 'formuser',
                'email': 'form@example.com',
                'password1': 'Complex123!',
                'password2': 'Complex123!',
            }
        )
        self.assertTrue(form.is_valid())

    def test_blank_data_is_invalid(self):
        form = UserForm(data={})
        self.assertFalse(form.is_valid())
        self.assertIn('username', form.errors)
        self.assertIn('password1', form.errors)

    def test_password_mismatch_is_invalid(self):
        form = UserForm(
            data={
                'username': 'mismatch',
                'email': 'm@example.com',
                'password1': 'Complex123!',
                'password2': 'DifferentPass1!',
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn('password2', form.errors)


class UserUpdateFormTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('updateuser', 'update@example.com', 'password')

    def test_valid_data(self):
        form = UserUpdateForm(
            data={
                'username': 'updateduser',
                'email': 'updated@example.com',
            },
            instance=self.user,
        )
        self.assertTrue(form.is_valid())


class CustomerSignUpFormTests(TestCase):
    def _data(self, **overrides):
        data = {
            'username': 'naturaluser',
            'email': 'natural@example.com',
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
            'accept_terms': True,
        }
        data.update(overrides)
        return data

    def test_natural_requires_identity_document(self):
        form = CustomerSignUpForm(data=self._data(identity_document=''))
        self.assertFalse(form.is_valid())
        self.assertIn('identity_document', form.errors)

    def test_natural_rejects_taken_identity_document(self):
        natural_customer(identity_document='34111234567')
        form = CustomerSignUpForm(data=self._data(identity_document='34111234567'))
        self.assertFalse(form.is_valid())
        self.assertIn(CUSTOMER_IDENTITY_TAKEN_ERROR, form.errors['identity_document'])

    def test_natural_saves_customer_with_identity_document(self):
        form = CustomerSignUpForm(data=self._data())
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        customer = Customer.objects.get(user=user)
        self.assertEqual(customer.identity_document, '80010112345')

    def test_juridica_does_not_require_identity_document(self):
        form = CustomerSignUpForm(
            data=self._data(
                username='empresauser',
                email='empresa@example.com',
                client_type=Customer.ClientType.JURIDICA,
                identity_document='',
                company_name='Mi Empresa S.A.',
                reeup='211.0.6749',
                nit='12345678901',
            )
        )
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        customer = Customer.objects.get(user=user)
        self.assertIsNone(customer.identity_document)
