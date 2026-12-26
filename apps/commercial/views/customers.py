import contextlib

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

from apps.commercial.activity import customer_activity_log
from apps.commercial.forms.customer import (
    CustomerForm,
    CustomerForUserForm,
    CustomerUpdateForm,
)
from apps.commercial.models import Customer, ServiceSubscription
from apps.commercial.notifications import notificar_cliente_desactivado
from apps.core.utils import log_action
from apps.user_auth import scopes
from apps.user_auth.models import Profile


class CustomerListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    template_name = 'pages/commercial/customer/list.html'
    model = Customer
    permission_required = 'commercial.view_customer'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Clientes'
        context['parent'] = 'comercial'
        context['segment'] = 'clientes'
        context['btn'] = 'Nuevo cliente'
        context['url_create'] = reverse_lazy('commercial:cliente_create')
        context['url_list'] = reverse_lazy('commercial:cliente_list')
        context['is_superuser'] = self.request.user.is_superuser
        context['objects'] = Customer.objects.all().select_related('user')
        return context


class CustomerCreateView(LoginRequiredMixin, PermissionRequiredMixin, CreateView):
    model = Customer
    form_class = CustomerForm
    template_name = 'pages/commercial/customer/create.html'
    permission_required = 'commercial.add_customer'
    success_url = reverse_lazy('commercial:cliente_list')
    url_redirect = success_url

    def form_valid(self, form):
        response = super().form_valid(form)
        customer = self.object

        log_action(
            user=self.request.user,
            obj=customer,
            action_flag=ADDITION,
            message=f'Se creó un nuevo cliente: {customer.user.username}.',
        )

        messages.success(
            self.request,
            f'Cliente creado con éxito. Nombre de usuario: {customer.user.username}',
            extra_tags='success',
        )
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Nuevo cliente'
        context['parent'] = 'comercial'
        context['segment'] = 'cliente'
        context['url_list'] = self.success_url
        return context


class CustomerUpdateView(
    LoginRequiredMixin, PermissionRequiredMixin, UserPassesTestMixin, UpdateView
):
    model = Customer
    form_class = CustomerUpdateForm
    template_name = 'pages/commercial/customer/update.html'
    permission_required = 'commercial.change_customer'
    success_url = reverse_lazy('commercial:cliente_list')
    url_redirect = success_url

    def get_object(self, queryset=None):
        uuid = self.kwargs.get('uuid')
        return get_object_or_404(Customer, uuid=uuid)

    def form_valid(self, form):
        response = super().form_valid(form)

        log_action(
            user=self.request.user,
            obj=self.object,
            action_flag=CHANGE,
            message=f'Se actualizó el cliente: {self.object.user.username}.',
        )

        messages.success(
            self.request, 'El cliente ha sido actualizado con éxito.', extra_tags='warning'
        )
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Editar cliente'
        context['parent'] = 'comercial'
        context['segment'] = 'cliente'
        context['url_list'] = self.success_url
        context['activity_entries'] = customer_activity_log(self.object)
        return context

    def test_func(self):
        return self.request.user.is_superuser or self.get_object().user == self.request.user


class CustomerDeleteView(LoginRequiredMixin, PermissionRequiredMixin, View):
    """Soft delete: desactiva el cliente sin borrar su usuario."""

    permission_required = 'commercial.delete_customer'

    def post(self, request, uuid):
        customer = get_object_or_404(Customer, uuid=uuid)
        if not customer.record_active:
            messages.warning(request, 'El cliente ya estaba desactivado.')
            return redirect('commercial:cliente_list')
        # La baja del cliente no toca sus suscripciones: lo que se cuenta acá es
        # justo lo que va a seguir vivo después, y es lo que nadie ve en pantalla.
        vivas = ServiceSubscription.objects.filter(customer=customer, record_active=True).count()
        customer.delete()
        log_action(
            user=self.request.user,
            obj=customer,
            action_flag=DELETION,
            message=f'Cliente desactivado: {customer.display_name}.',
        )
        if vivas:
            notificar_cliente_desactivado(customer, vivas)
        messages.success(request, 'Cliente desactivado con éxito.')
        return redirect('commercial:cliente_list')


class CustomerHardDeleteView(LoginRequiredMixin, UserPassesTestMixin, View):
    """Eliminación física permanente (solo superusuarios)."""

    def test_func(self):
        return self.request.user.is_superuser

    def post(self, request, uuid):
        customer = get_object_or_404(Customer, uuid=uuid)
        # `company_name` es NULL en una natural: el mensaje que ve el operador
        # decía literalmente "Cliente None eliminado permanentemente".
        # `display_name` es el nombre que se muestra, para cualquier tipo de
        # cliente, y es el único valor que se usa en el log y en el mensaje.
        customer_name = customer.display_name
        user = customer.user
        log_action(
            user=self.request.user,
            obj=customer,
            action_flag=DELETION,
            message=f'Cliente eliminado físicamente: {customer_name}.',
        )
        customer.hard_delete()
        if user and user.pk != self.request.user.pk:
            with contextlib.suppress(Exception):
                user.delete()
        messages.success(request, f'Cliente {customer_name} eliminado permanentemente.')
        return redirect('commercial:cliente_list')


class CustomerCreateForUserView(LoginRequiredMixin, PermissionRequiredMixin, CreateView):
    model = Customer
    form_class = CustomerForUserForm
    template_name = 'pages/commercial/customer/create_for_user.html'
    permission_required = 'commercial.add_customer'
    success_url = reverse_lazy('commercial:cliente_list')
    url_redirect = success_url

    def dispatch(self, request, *args, **kwargs):
        # El aviso de abajo nombra el alcance del destino: sin el permiso no hay
        # mensaje, y un anónimo va al login sin que se resuelva el perfil.
        if not (request.user.is_superuser or request.user.has_perm('commercial.add_customer')):
            return super().dispatch(request, *args, **kwargs)
        uuid = self.kwargs.get('user_uuid')
        self.user = get_object_or_404(Profile, uuid=uuid).user
        if hasattr(self.user, 'commercial_customer'):
            messages.warning(request, 'Este usuario ya tiene un perfil de cliente.')
            return redirect('commercial:cliente_list')
        labels = self._internal_scope_labels()
        if labels:
            messages.error(
                request,
                'Este usuario ya tiene alcance interno '
                f'({", ".join(labels)}). Un cliente del portal '
                'no puede tener permisos de trabajo: revocá su alcance antes de crear '
                'el perfil de cliente.',
            )
            return redirect('commercial:cliente_list')
        return super().dispatch(request, *args, **kwargs)

    def _internal_scope_labels(self):
        """Módulos y estaciones guardados que hacen del usuario un trabajador.

        Mira lo guardado, no lo proyectado: un trabajador que perdió el staff
        conserva sus filas y sigue sin poder ser cliente del portal.
        """
        labels = [
            f'{module} - {level}'
            for module, level in sorted(scopes.stored_module_grants(self.user).items())
        ]
        labels += [
            f'Estacion {number} - {role}'
            for number, roles in sorted(scopes.stored_station_grants(self.user).items())
            for role in sorted(roles)
        ]
        return labels

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.user
        return kwargs

    def form_valid(self, form):
        response = super().form_valid(form)
        customer = self.object

        log_action(
            user=self.request.user,
            obj=customer,
            action_flag=ADDITION,
            message=f'Cliente creado desde usuario existente: {customer.user.username}.',
        )

        messages.success(
            self.request,
            f'Datos de cliente completados para {customer.user.username}.',
            extra_tags='success',
        )
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Completar datos del cliente'
        context['parent'] = 'comercial'
        context['segment'] = 'clientes'
        context['url_list'] = self.success_url
        context['customer_user'] = self.user
        return context
