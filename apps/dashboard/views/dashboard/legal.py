"""Dashboard legal por perfil (047)."""

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.views.generic import TemplateView

from apps.dashboard.services.legal_dashboard import (
    get_legal_dashboard_context,
    has_legal_dashboard_access,
)


class LegalDashboardView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    template_name = 'pages/dashboard/legal.html'

    def test_func(self):
        return has_legal_dashboard_access(self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(get_legal_dashboard_context())
        context.update(
            {
                'title': 'Resumen Legal',
                'parent': 'Dashboard',
                'segment': 'dashboard_legal',
            }
        )
        return context
