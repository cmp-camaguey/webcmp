from django.contrib import messages
from django.contrib.admin.models import ADDITION, CHANGE, DELETION
from django.contrib.auth.mixins import (
    LoginRequiredMixin,
    PermissionRequiredMixin,
    UserPassesTestMixin,
)
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views.generic import CreateView, ListView, UpdateView, View

from apps.core.utils import log_action
from apps.meteo.forms.station import StationForm
from apps.meteo.models import Station
from apps.user_auth import scopes


class StationListView(LoginRequiredMixin, UserPassesTestMixin, ListView):
    template_name = 'pages/meteo/station/list.html'
    model = Station

    def test_func(self):
        user = self.request.user
        return (
            user.is_superuser
            or user.has_perm('meteo.view_station')
            or bool(scopes.granted_station_numbers(user))
        )

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        # Quien administra el módulo ve todas; un jefe ve solo las suyas.
        if user.is_superuser or user.has_perm('meteo.view_station'):
            return queryset
        return queryset.filter(number__in=scopes.granted_station_numbers(user))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        can_edit_all = user.is_superuser or user.has_perm('meteo.change_station')
        context['title'] = 'Estaciones'
        context['parent'] = 'meteorologia'
        context['segment'] = 'estacion'
        context['btn'] = 'Nueva estación'
        context['url_create'] = reverse_lazy('meteo:estacion_create')
        context['url_list'] = reverse_lazy('meteo:estacion_list')
        context['is_superuser'] = user.is_superuser
        context['can_edit_all_stations'] = can_edit_all
        context['editable_numbers'] = (
            set() if can_edit_all else scopes.editable_station_numbers(user)
        )
        context['objects'] = self.get_queryset().select_related('province')
        return context


class StationCreateView(LoginRequiredMixin, PermissionRequiredMixin, CreateView):
    model = Station
    form_class = StationForm
    template_name = 'pages/meteo/station/create.html'
    permission_required = 'meteo.add_station'
    success_url = reverse_lazy('meteo:estacion_list')
    url_redirect = success_url

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(
            user=self.request.user,
            obj=self.object,
            action_flag=ADDITION,
            message=f'Se creó una nueva estación: {self.object.name}.',
        )
        messages.success(
            self.request, 'La estación ha sido creada con éxito.', extra_tags='success'
        )
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Nueva estación'
        context['parent'] = 'meteorologia'
        context['segment'] = 'estacion'
        context['url_list'] = reverse_lazy('meteo:estacion_list')
        return context


class StationUpdateView(LoginRequiredMixin, UserPassesTestMixin, UpdateView):
    model = Station
    form_class = StationForm
    template_name = 'pages/meteo/station/update.html'
    success_url = reverse_lazy('meteo:estacion_list')
    url_redirect = success_url

    def get_object(self, queryset=None):
        uuid = self.kwargs.get('uuid')
        return get_object_or_404(Station, uuid=uuid)

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(
            user=self.request.user,
            obj=self.object,
            action_flag=CHANGE,
            message=f'Se actualizó la estación: {self.object.name}.',
        )
        messages.success(
            self.request, 'La estación ha sido actualizada con éxito.', extra_tags='warning'
        )
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Editar estación'
        context['parent'] = 'meteorologia'
        context['segment'] = 'estacion'
        context['url_list'] = reverse_lazy('meteo:estacion_list')
        return context

    def test_func(self):
        return scopes.can_edit_station(self.request.user, self.get_object())


class StationDeleteView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = 'meteo.delete_station'

    def post(self, request, uuid):
        station = get_object_or_404(Station, uuid=uuid)
        log_action(
            user=self.request.user,
            obj=station,
            action_flag=DELETION,
            message=f'Se eliminó la estación {station.name}.',
        )
        try:
            station.delete()
            messages.success(request, 'Estación eliminada con éxito.')
        except Exception as e:
            messages.error(request, str(e))
        return redirect('meteo:estacion_list')
