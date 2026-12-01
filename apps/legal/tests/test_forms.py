from datetime import date

from django.test import TestCase

from apps.commercial.tests.factories import make_user, natural_customer
from apps.legal.forms.contract import ContractForm


class ContractFormTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user('conform')
        cls.customer = natural_customer(
            cls.user, address='Addr', phone='12345678', account='1234567890123456'
        )

    def test_valid_contract_form(self):
        form = ContractForm(
            data={
                'customer': self.customer.pk,
                'number': 'CONT-001',
                'start_date': date.today().isoformat(),
                'validity_years': '2',
            }
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_contract_saves(self):
        form = ContractForm(
            data={
                'customer': self.customer.pk,
                'number': 'CONT-002',
                'start_date': date.today().isoformat(),
                'validity_years': '2',
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        contract = form.save()
        self.assertIsNotNone(contract.pk)
