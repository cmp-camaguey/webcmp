from django.views.generic import TemplateView


class AyudaIndexView(TemplateView):
    template_name = 'pages/ayuda/index.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Guía de usuario'
        context['parent'] = ''
        context['segment'] = 'ayuda'
        return context


class AyudaComenzandoView(TemplateView):
    template_name = 'pages/ayuda/comenzando.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Comenzando'
        context['parent'] = 'ayuda'
        context['segment'] = 'ayuda_comenzando'
        return context


class AyudaPortalView(TemplateView):
    template_name = 'pages/ayuda/portal.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Portal público'
        context['parent'] = 'ayuda'
        context['segment'] = 'ayuda_portal'
        return context


class AyudaPanelView(TemplateView):
    template_name = 'pages/ayuda/panel.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Panel administrativo'
        context['parent'] = 'ayuda'
        context['segment'] = 'ayuda_panel'
        return context


class AyudaServiciosView(TemplateView):
    template_name = 'pages/ayuda/servicios.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Servicios comerciales'
        context['parent'] = 'ayuda'
        context['segment'] = 'ayuda_servicios'
        return context


class AyudaPreguntasView(TemplateView):
    template_name = 'pages/ayuda/preguntas.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Preguntas frecuentes'
        context['parent'] = 'ayuda'
        context['segment'] = 'ayuda_preguntas'
        return context
