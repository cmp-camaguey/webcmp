"""Dashboard de cliente (045)."""

import json

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.views.generic import TemplateView

from apps.commercial.activity import customer_activity_log
from apps.commercial.models import Certificate, Customer, Invoice, ServiceSubscription
from apps.commercial.scope import is_client


class ClientDashboardView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    template_name = 'pages/dashboard/cliente.html'

    def test_func(self):
        user = self.request.user
        return is_client(user) and not user.is_superuser

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        customer = Customer.objects.filter(user=self.request.user).first()
        subs = ServiceSubscription.objects.none()
        invoices = Invoice.objects.none()
        certificates = Certificate.objects.none()
        activity = []
        if customer:
            activity = list(customer_activity_log(customer, limit=5))
            subs = ServiceSubscription.objects.filter(
                customer=customer, record_active=True
            ).select_related('service')
            invoices = Invoice.objects.filter(customer=customer, record_active=True).order_by(
                '-issue_date'
            )[:10]
            # El certificado cuelga de la suscripción, no del cliente: el filtro
            # por titular es `subscription__customer`.
            certificates = (
                Certificate.objects.filter(subscription__customer=customer, record_active=True)
                .select_related('subscription__service')
                .order_by('-issued_date')[:10]
            )
        active = subs.filter(payment_status='paid').count()
        pending = subs.filter(payment_status='pending').count()
        requested = subs.filter(payment_status='requested').count()
        all_subs = subs.order_by('-start_date', '-id')
        context.update(
            {
                'title': 'Mi panel',
                'parent': 'Dashboard',
                'segment': 'dashboard_cliente',
                'client_active_subs': subs.filter(payment_status='paid'),
                'client_pending_subs': subs.filter(payment_status='pending'),
                'client_requested_subs': subs.filter(payment_status='requested'),
                'client_all_subs': all_subs[:10],
                'client_subs_count': all_subs.count(),
                'client_invoices': invoices,
                'client_certificates': certificates,
                'client_activity': activity,
                'subs_chart_labels': json.dumps(['Activas', 'Pendientes', 'Solicitadas']),
                'subs_chart_values': json.dumps([active, pending, requested]),
            }
        )
        return context
