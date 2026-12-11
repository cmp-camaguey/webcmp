"""Contexto del dashboard legal (047).

Los contratos guardan `start_date` y `validity_years`; el vencimiento es una
propiedad derivada (`end_date`), así que la base no puede ordenar ni filtrar por
él y el cálculo se hace en una sola pasada sobre los contratos activos.
"""

from __future__ import annotations

from django.utils import timezone

from apps.commercial.scope import is_client
from apps.core.models import DataSubjectRequest, PublicInformationRequest
from apps.legal.models import Contract

LEGAL_VIEW_PERMS = (
    'legal.view_contract',
    'core.view_datasubjectrequest',
    'core.view_publicinformationrequest',
    'core.view_termschangenotice',
    'core.view_budgetperiod',
    'core.view_accountabilityreport',
    'core.view_complianceprocedure',
    'core.view_institutionalpage',
)

EXPIRING_WINDOW_DAYS = 30
NEXT_EXPIRING_LIMIT = 5
RECENT_REQUEST_LIMIT = 5


def has_legal_dashboard_access(user) -> bool:
    if not user or not user.is_authenticated:
        return False
    if is_client(user) and not user.is_superuser:
        return False
    return bool(user.is_superuser or any(user.has_perm(p) for p in LEGAL_VIEW_PERMS))


def _contract_metrics(today):
    """Cuenta vigentes/por vencer/vencidos y arma los próximos vencimientos."""
    soon = today + timezone.timedelta(days=EXPIRING_WINDOW_DAYS)
    active = 0
    expiring = 0
    expired = 0
    upcoming = []

    contratos = Contract.objects.filter(record_active=True).select_related('customer')
    for contract in contratos:
        end = contract.end_date
        if end < today:
            expired += 1
            continue
        if contract.start_date > today:
            continue
        active += 1
        if end <= soon:
            expiring += 1
        upcoming.append((end, contract))

    upcoming.sort(key=lambda item: (item[0], item[1].number))
    next_expiring = [
        {'contract': contract, 'end_date': end, 'days_left': (end - today).days}
        for end, contract in upcoming[:NEXT_EXPIRING_LIMIT]
    ]
    return active, expiring, expired, next_expiring


def _pending_requests(model):
    return model.objects.filter(
        status__in=[model.Status.PENDIENTE, model.Status.EN_PROCESO]
    ).order_by('-created_at')


def get_legal_dashboard_context():
    today = timezone.localdate()
    active_contracts, expiring_contracts, expired_contracts, next_expiring = _contract_metrics(
        today
    )

    pending_dsar = _pending_requests(DataSubjectRequest)
    pending_pir = _pending_requests(PublicInformationRequest)

    return {
        'active_contracts': active_contracts,
        'expiring_contracts': expiring_contracts,
        'expired_contracts': expired_contracts,
        'next_expiring': next_expiring,
        'pending_dsar': pending_dsar.count(),
        'pending_pir': pending_pir.count(),
        'recent_dsar': list(pending_dsar[:RECENT_REQUEST_LIMIT]),
        'recent_pir': list(pending_pir[:RECENT_REQUEST_LIMIT]),
    }
