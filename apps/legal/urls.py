from django.urls import path

from apps.legal.views import (
    ContractCreateView,
    ContractDeleteView,
    ContractDetailView,
    ContractHardDeleteView,
    ContractListView,
)

app_name = 'legal'

urlpatterns = [
    path('contratos/', ContractListView.as_view(), name='contrato_list'),
    path('crear/contrato/', ContractCreateView.as_view(), name='contrato_create'),
    path('detalle/contrato/<uuid:uuid>/', ContractDetailView.as_view(), name='contrato_detail'),
    path('eliminar/contrato/<uuid:uuid>/', ContractDeleteView.as_view(), name='contrato_delete'),
    path(
        'eliminar/contrato/<uuid:uuid>/permanente/',
        ContractHardDeleteView.as_view(),
        name='contrato_hard_delete',
    ),
]
