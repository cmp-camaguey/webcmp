from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.http import Http404
from django.views.generic import TemplateView

from apps.ayuda import roles
from apps.commercial.scope import is_client
from apps.user_auth import scopes


class AyudaPublicMixin:
    """Contexto común de la ayuda pública (visitantes y clientes)."""

    section = ''

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context['parent'] = 'ayuda'
        context['segment'] = f'ayuda_{self.section}' if self.section else 'ayuda'
        context['viewer_role'] = 'cliente' if is_client(user) else 'visitante'
        context['viewer_is_client'] = is_client(user)
        return context


class AyudaIndexView(AyudaPublicMixin, TemplateView):
    template_name = 'pages/ayuda/index.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Ayuda'
        return context


class AyudaComenzandoView(AyudaPublicMixin, TemplateView):
    template_name = 'pages/ayuda/comenzando.html'
    section = 'comenzando'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Comenzando'
        return context


class AyudaPortalView(AyudaPublicMixin, TemplateView):
    template_name = 'pages/ayuda/portal.html'
    section = 'portal'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Portal público'
        return context


class AyudaServiciosView(AyudaPublicMixin, TemplateView):
    template_name = 'pages/ayuda/servicios.html'
    section = 'servicios'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Servicios comerciales'
        return context


class AyudaClienteView(AyudaPublicMixin, TemplateView):
    template_name = 'pages/ayuda/cliente.html'
    section = 'cliente'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Guía del cliente'
        return context


class AyudaPreguntasView(AyudaPublicMixin, TemplateView):
    template_name = 'pages/ayuda/preguntas.html'
    section = 'preguntas'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Preguntas frecuentes'
        return context


class AyudaPanelView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    """Ayuda para trabajadores: resumen de roles y acceso a las guías por área."""

    template_name = 'pages/ayuda/panel.html'

    def test_func(self):
        return roles.staff_gate(self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context['title'] = 'Panel administrativo'
        context['parent'] = 'ayuda'
        context['segment'] = 'ayuda_panel'
        context['role_cards'] = roles.role_cards(user)
        context['access_summary'] = roles.access_summary(user)
        return context


class AyudaPanelRolView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    """Guía de un área del panel, solo para staff con acceso a esa área."""

    def dispatch(self, request, *args, **kwargs):
        self.role_key = kwargs.get('role')
        if self.role_key not in roles.ROLES:
            raise Http404
        return super().dispatch(request, *args, **kwargs)

    def get_template_names(self):
        return [f'pages/ayuda/panel_{self.role_key}.html']

    def test_func(self):
        return roles.has_role(self.request.user, self.role_key)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        role = roles.ROLES[self.role_key]
        context['title'] = role['title']
        context['parent'] = 'ayuda'
        context['segment'] = f'ayuda_panel_{self.role_key}'
        context['role'] = role
        context['role_key'] = self.role_key
        context['role_level'] = roles.role_level(user, self.role_key)
        context['role_cards'] = roles.role_cards(user)
        context['can_create_users'] = scopes.can_create_users(user)
        return context
