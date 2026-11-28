import calendar
import uuid
from datetime import date

from django.core.validators import MinValueValidator
from django.db import models

from apps.commercial.models import Customer, mes_siguiente, primer_dia_del_mes
from apps.core.models import SoftDeleteModel


class ContractQuerySet(models.QuerySet):
    def vigente_para(self, customer, fecha):
        """El contrato que cubre `fecha`, el más reciente si hay renovaciones.

        El vencimiento se filtra en Python: `end_date` es una propiedad derivada
        de `start_date` + `validity_years`, así que la base no puede compararla.
        Con renovaciones cada contrato tiene su propio rango y gana el más
        reciente (mayor `start_date`) que todavía cubre `fecha`.
        """
        candidatos = self.filter(customer=customer, start_date__lte=fecha).order_by('-start_date')
        for contrato in candidatos:
            if contrato.end_date >= fecha:
                return contrato
        return None


class Contract(SoftDeleteModel):
    objects = ContractQuerySet.as_manager()

    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name='contracts',
        verbose_name='Cliente',
    )
    number = models.CharField(max_length=50, verbose_name='Número de contrato')
    start_date = models.DateField(verbose_name='Fecha')
    validity_years = models.PositiveSmallIntegerField(
        default=2,
        validators=[MinValueValidator(1)],
        verbose_name='Vigencia (años)',
    )

    class Meta:
        verbose_name = 'Contrato'
        verbose_name_plural = 'Contratos'
        default_permissions = ()
        permissions = (
            ('view_contract', 'Ver'),
            ('add_contract', 'Añadir'),
            ('change_contract', 'Editar'),
            ('delete_contract', 'Eliminar'),
        )
        ordering = ('-start_date',)

    def __str__(self):
        return f'Contrato {self.number} - {self.customer.display_name}'

    @property
    def end_date(self):
        """Fin de vigencia derivado: `start_date` + `validity_years` años.

        No se edita ni se guarda: `start_date` y `validity_years` son las dos
        únicas fuentes de verdad, así que no pueden divergir. Con 29/02 como
        inicio y un número de años que no cae en bisiesto, el vencimiento es
        28/02 (no 01/03): es la convención de fechas del CMP.
        """
        anio = self.start_date.year + self.validity_years
        mes = self.start_date.month
        dia = min(self.start_date.day, calendar.monthrange(anio, mes)[1])
        return date(anio, mes, dia)

    def cubre(self, fecha):
        """Este contrato cubre `fecha`."""
        return self.start_date <= fecha <= self.end_date

    @staticmethod
    def cubre_rango(customer, inicio, fin):
        """Si cada mes de `inicio`..`fin` cae en algún contrato del cliente.

        Con varios contratos encadenados por renovación el rango puede estar
        repartido entre ellos, así que alcanza con que la vigencia se solape
        completa, no con que un solo contrato lo abarque.

        Sólo cuentan los contratos activos: el borrado es lógico y sin el filtro
        un contrato desactivado seguiría autorizando facturas.
        """
        contratos = list(customer.contracts.filter(record_active=True).order_by('start_date'))
        mes = primer_dia_del_mes(inicio)
        while mes <= fin:
            if not any(contrato.cubre(mes) for contrato in contratos):
                return False
            mes = mes_siguiente(mes)
        return True
