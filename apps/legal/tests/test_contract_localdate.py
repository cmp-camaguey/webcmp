"""La fecha del contrato debe ser el día local, nunca el día UTC."""

from datetime import UTC, datetime
from unittest.mock import patch

from django.urls import reverse

from apps.commercial.tests.test_invoice_regeneration import RegenerarCasoBase
from apps.legal.models import Contract


class ContractLocaldateTests(RegenerarCasoBase):
    # UTC 2026-10-04T02:30 == Havana 2026-10-03 22:30. La fecha UTC ya rodó.
    FIXED_UTC = datetime(2026, 10, 4, 2, 30, 0, tzinfo=UTC)
    LOCAL_DATE = datetime(2026, 10, 3).date()
    UTC_DATE = datetime(2026, 10, 4).date()

    def test_contract_generated_in_the_evening_is_dated_today_not_tomorrow(self):
        with patch('django.utils.timezone.now', return_value=self.FIXED_UTC):
            from django.utils import timezone

            self.assertEqual(timezone.localdate(), self.LOCAL_DATE)
            self.assertNotEqual(timezone.localdate(), self.UTC_DATE)

            url = reverse('legal:contrato_create')
            formulario = self.client.get(url)
            self.assertEqual(formulario.status_code, 200)
            inicio = formulario.context['form'].fields['start_date'].initial

            response = self.client.post(
                url,
                {
                    'customer': self.customer.pk,
                    'number': 'CONT-LOCAL-001',
                    'start_date': inicio.isoformat(),
                    'validity_years': '2',
                },
            )

        self.assertEqual(response.status_code, 302)

        contract = Contract.objects.get(number='CONT-LOCAL-001')
        self.assertEqual(
            contract.start_date,
            self.LOCAL_DATE,
            msg='El contrato se fechó con el día UTC; en la ventana de 20:00-23:59 '
            'eso produce un contrato con fecha futura.',
        )
