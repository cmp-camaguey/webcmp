from django.conf import settings
from django.contrib import messages
from django.contrib.admin.models import CHANGE
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.generic import UpdateView

from apps.core.forms.site_configuration import SiteConfigurationForm
from apps.core.models import ActivityLog, SiteConfiguration
from apps.core.utils import log_action


class SiteConfigurationUpdateView(LoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    model = SiteConfiguration
    form_class = SiteConfigurationForm
    template_name = 'pages/core/site/settings.html'
    success_url = reverse_lazy('core:site_configuration')
    permission_required = 'core.change_siteconfiguration'

    THEME_PALETTE = [
        ('Azul', '#066fd1'),
        ('Celeste', '#4299e1'),
        ('Índigo', '#4263eb'),
        ('Púrpura', '#ae3ec9'),
        ('Rosa', '#d6336c'),
        ('Rojo', '#d63939'),
        ('Naranja', '#f76707'),
        ('Amarillo', '#f59f00'),
        ('Lima', '#74b816'),
        ('Verde', '#2fb344'),
        ('Verde azulado', '#0ca678'),
        ('Cian', '#17a2b8'),
    ]
    THEME_FIELDS = ('primary_color', 'theme_base', 'theme_font', 'theme_radius')
    THEME_DEFAULTS = {
        'primary_color': '#2b4b9b',
        'theme_base': 'neutral',
        'theme_font': 'sans-serif',
        'theme_radius': '1',
    }
    SCHEDULE_FIELDS = ('timezone_mode', 'utc_offset_hours', 'time_format')

    def get_object(self, queryset=None):
        return SiteConfiguration.get_instance()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Sitio'
        context['parent'] = 'configuracion'
        context['segment'] = 'core:site_configuration'
        context['url_list'] = reverse_lazy('core:site_configuration')
        context['server_timezone'] = settings.TIME_ZONE
        context['theme_palette'] = self.THEME_PALETTE
        return context

    def _current_form_data(self, site):
        """Valores actuales del objeto para validar un cambio parcial."""
        return {
            'primary_color': site.primary_color,
            'theme_base': site.theme_base,
            'theme_font': site.theme_font,
            'theme_radius': site.theme_radius,
            'timezone_mode': site.timezone_mode,
            'utc_offset_hours': site.utc_offset_hours,
            'time_format': site.time_format,
        }

    def _form_errors(self, form):
        return {field: [str(error) for error in errors] for field, errors in form.errors.items()}

    def _validate_partial(self, request, site, fields, files=None):
        """Valida el formulario completo con los campos del POST y los actuales."""
        data = self._current_form_data(site)
        for name in fields:
            if name in request.POST:
                data[name] = request.POST[name]
        form = SiteConfigurationForm(data, files or {}, instance=site)
        if not form.is_valid():
            return None, self._form_errors(form)
        return form, None

    def _live_theme(self, request, site):
        form, errors = self._validate_partial(request, site, self.THEME_FIELDS)
        if errors:
            return JsonResponse({'ok': False, 'errors': errors}, status=400)
        for name in self.THEME_FIELDS:
            setattr(site, name, form.cleaned_data[name])
        site.save(update_fields=list(self.THEME_FIELDS))
        log_action(
            user=request.user,
            obj=site,
            action_flag=CHANGE,
            message='Tema del sitio actualizado',
        )
        theme = {name: getattr(site, name) for name in self.THEME_FIELDS}
        return JsonResponse({'ok': True, 'theme': theme})

    def _live_schedule(self, request, site):
        form, errors = self._validate_partial(request, site, self.SCHEDULE_FIELDS)
        if errors:
            return JsonResponse({'ok': False, 'errors': errors}, status=400)
        for name in self.SCHEDULE_FIELDS:
            setattr(site, name, form.cleaned_data[name])
        site.save(update_fields=list(self.SCHEDULE_FIELDS))
        log_action(
            user=request.user,
            obj=site,
            action_flag=CHANGE,
            message='Horario y formato de hora del sitio actualizados',
        )
        schedule = {name: getattr(site, name) for name in self.SCHEDULE_FIELDS}
        return JsonResponse({'ok': True, 'schedule': schedule})

    def _live_image(self, request, site, field):
        upload = request.FILES.get(field)
        if upload is None:
            return JsonResponse(
                {'ok': False, 'errors': {field: ['No se recibió ningún archivo.']}},
                status=400,
            )
        form, errors = self._validate_partial(
            request, site, self.THEME_FIELDS + self.SCHEDULE_FIELDS, {field: upload}
        )
        if errors:
            return JsonResponse({'ok': False, 'errors': errors}, status=400)
        label = 'logo' if field == 'brand_logo' else 'favicon'
        site = self.get_object()
        setattr(site, field, form.cleaned_data[field])
        site.save(update_fields=[field])
        log_action(
            user=request.user,
            obj=site,
            action_flag=CHANGE,
            message=f'{label.capitalize()} del sitio actualizado',
        )
        return JsonResponse({'ok': True, 'field': field, 'url': getattr(site, field).url})

    def post(self, request, *args, **kwargs):
        is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        if 'delete_logo' in request.POST:
            site = self.get_object()
            site.brand_logo.delete(save=False)
            site.save()
            log_action(
                user=request.user,
                obj=site,
                action_flag=CHANGE,
                message='Logo del sitio eliminado',
            )
            if is_ajax:
                return JsonResponse({'ok': True, 'field': 'brand_logo'})
            messages.success(
                self.request, 'El logo ha sido eliminado con éxito.', extra_tags='danger'
            )
            return redirect(self.success_url)
        if 'delete_favicon' in request.POST:
            site = self.get_object()
            site.favicon.delete(save=False)
            site.save()
            log_action(
                user=request.user,
                obj=site,
                action_flag=CHANGE,
                message='Favicon del sitio eliminado',
            )
            if is_ajax:
                return JsonResponse({'ok': True, 'field': 'favicon'})
            messages.success(
                self.request, 'El favicon ha sido eliminado con éxito.', extra_tags='danger'
            )
            return redirect(self.success_url)
        if 'reset_theme_defaults' in request.POST:
            site = self.get_object()
            for name, value in self.THEME_DEFAULTS.items():
                setattr(site, name, value)
            site.save()
            log_action(
                user=request.user,
                obj=site,
                action_flag=CHANGE,
                message='Tema restablecido a los valores por defecto',
            )
            if is_ajax:
                return JsonResponse({'ok': True, 'theme': dict(self.THEME_DEFAULTS)})
            messages.success(
                self.request, 'El tema ha sido restablecido a los valores por defecto.'
            )
            return redirect(self.success_url)
        if 'live_theme' in request.POST:
            return self._live_theme(request, self.get_object())
        if 'live_schedule' in request.POST:
            return self._live_schedule(request, self.get_object())
        if 'live_logo' in request.POST:
            return self._live_image(request, self.get_object(), 'brand_logo')
        if 'live_favicon' in request.POST:
            return self._live_image(request, self.get_object(), 'favicon')
        if 'toggle_maintenance' in request.POST:
            # Instant AJAX toggle from the maintenance switch (superuser only).
            if not request.user.is_superuser:
                return JsonResponse(
                    {'ok': False, 'error': 'Solo los superusuarios pueden cambiar el modo.'},
                    status=403,
                )
            site = self.get_object()
            site.maintenance_mode = request.POST.get('maintenance_mode') == '1'
            site.save()
            verb = 'activó' if site.maintenance_mode else 'desactivó'
            log_action(
                user=request.user,
                obj=site,
                action_flag=ActivityLog.ACTIVITY_MAINTENANCE,
                message=f'El usuario {request.user.username} {verb} el modo de mantenimiento.',
            )
            return JsonResponse({'ok': True, 'maintenance_mode': site.maintenance_mode})
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        self.object = form.save()
        log_action(
            user=self.request.user,
            obj=self.object,
            action_flag=CHANGE,
            message='Configuración del sitio actualizada',
        )
        messages.success(self.request, 'Configuración del sitio guardada correctamente.')
        return redirect(self.success_url)
