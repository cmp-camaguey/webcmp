from django.contrib import messages
from django.contrib.admin.models import ADDITION, DELETION
from django.contrib.auth.mixins import (
    LoginRequiredMixin,
    PermissionRequiredMixin,
    UserPassesTestMixin,
)
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, DetailView, ListView, View

from apps.core.utils import log_action
from apps.legal.forms.contract import ContractForm
from apps.legal.models import Contract


class ContractListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    model = Contract
    template_name = 'pages/legal/contract/list.html'
    permission_required = 'legal.view_contract'

    def get_queryset(self):
        return Contract.objects.select_related('customer__user').all()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Contratos'
        context['parent'] = 'legal'
        context['segment'] = 'contratos'
        context['btn'] = 'Nuevo contrato'
        context['url_create'] = reverse_lazy('legal:contrato_create')
        context['url_list'] = reverse_lazy('legal:contrato_list')
        context['is_superuser'] = self.request.user.is_superuser
        context['objects'] = self.get_queryset()
        return context


class ContractCreateView(LoginRequiredMixin, PermissionRequiredMixin, CreateView):
    model = Contract
    form_class = ContractForm
    template_name = 'pages/legal/contract/create.html'
    permission_required = 'legal.add_contract'
    success_url = reverse_lazy('legal:contrato_list')
    url_redirect = success_url

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(
            user=self.request.user,
            obj=self.object,
            action_flag=ADDITION,
            message=(
                f'Contrato {self.object.number} creado para {self.object.customer.display_name}.'
            ),
        )
        messages.success(self.request, 'Contrato creado con éxito.', extra_tags='success')
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Nuevo contrato'
        context['parent'] = 'legal'
        context['segment'] = 'contratos'
        context['url_list'] = self.success_url
        return context


class ContractDetailView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    model = Contract
    template_name = 'pages/legal/contract/detail.html'
    permission_required = 'legal.view_contract'

    def get_object(self, queryset=None):
        return get_object_or_404(
            Contract.objects.select_related('customer__user'),
            uuid=self.kwargs['uuid'],
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        contract = self.object
        end = contract.end_date
        days_delta = (end - today).days
        if not contract.record_active:
            vigencia_estado = 'desactivado'
        elif contract.start_date > today:
            vigencia_estado = 'no_vigente'
        elif end < today:
            vigencia_estado = 'vencido'
        elif days_delta <= 30:
            vigencia_estado = 'por_vencer'
        else:
            vigencia_estado = 'vigente'
        context['title'] = 'Detalle del contrato'
        context['parent'] = 'legal'
        context['segment'] = 'contratos'
        context['url_list'] = reverse_lazy('legal:contrato_list')
        context['vigencia_estado'] = vigencia_estado
        context['days_delta'] = days_delta
        context['days_abs'] = abs(days_delta)
        return context


class ContractDeleteView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = 'legal.delete_contract'

    def post(self, request, uuid):
        contract = get_object_or_404(Contract, uuid=uuid)
        if not contract.record_active:
            messages.warning(request, 'El contrato ya estaba desactivado.')
            return redirect('legal:contrato_list')
        contract.delete()
        log_action(
            user=self.request.user,
            obj=contract,
            action_flag=DELETION,
            message=f'Contrato desactivado: {contract.number}.',
        )
        messages.success(request, 'Contrato desactivado con éxito.')
        return redirect('legal:contrato_list')


class ContractHardDeleteView(LoginRequiredMixin, UserPassesTestMixin, View):
    """Eliminación física de contrato (solo superusuarios)."""

    def test_func(self):
        return self.request.user.is_superuser

    def post(self, request, uuid):
        contract = get_object_or_404(Contract, uuid=uuid)
        contract_number = contract.number
        contract.hard_delete()
        log_action(
            user=request.user,
            obj=contract,
            action_flag=DELETION,
            message=f'Contrato {contract_number} eliminado físicamente.',
        )
        messages.success(request, f'Contrato {contract_number} eliminado permanentemente.')
        return redirect('legal:contrato_list')
