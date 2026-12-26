"""Actividad comercial para el timeline de fichas y dashboard.

`ActivityLog` guarda el tipo de objeto (`content_type`) y el `object_id` como
texto. Estas funciones reúnen sólo las entradas de los objetos que cuelgan de un
cliente o una suscripción ya autorizados por la vista; el filtro nunca se
construye con datos del request, así que no expone movimientos de otros.
"""

from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from apps.commercial.models import Customer, Invoice, ServiceSubscription
from apps.core.models import ActivityLog

DEFAULT_LIMIT = 20


def _activity_entries(groups, limit=DEFAULT_LIMIT):
    query = Q()
    for model, object_ids in groups:
        ids = [str(pk) for pk in object_ids if pk is not None]
        if not ids:
            continue
        content_type = ContentType.objects.get_for_model(model)
        query |= Q(content_type=content_type, object_id__in=ids)
    if not query:
        return ActivityLog.objects.none()
    return (
        ActivityLog.objects.filter(query)
        .select_related('user')
        .order_by('-action_time', '-id')[:limit]
    )


def customer_activity_log(customer, limit=DEFAULT_LIMIT):
    """Entradas del cliente, sus suscripciones y las facturas que lo cubren.

    Las facturas por lote o multi-servicio pueden no colgar de
    `Invoice.subscription`: se incluyen también las que llegan por sus líneas.
    """
    subscription_ids = ServiceSubscription.objects.filter(customer=customer).values_list(
        'pk', flat=True
    )
    invoice_ids = (
        Invoice.objects.filter(
            Q(customer=customer)
            | Q(subscription__customer=customer)
            | Q(items__subscription__customer=customer)
        )
        .distinct()
        .values_list('pk', flat=True)
    )
    return _activity_entries(
        (
            (Customer, [customer.pk]),
            (ServiceSubscription, subscription_ids),
            (Invoice, invoice_ids),
        ),
        limit=limit,
    )


def subscription_activity_log(subscription, limit=DEFAULT_LIMIT):
    """Entradas de la suscripción y de las facturas vinculadas a ella."""
    invoice_ids = (
        Invoice.objects.for_subscription(subscription).distinct().values_list('pk', flat=True)
    )
    return _activity_entries(
        (
            (ServiceSubscription, [subscription.pk]),
            (Invoice, invoice_ids),
        ),
        limit=limit,
    )
