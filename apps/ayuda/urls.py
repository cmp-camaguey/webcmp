from django.urls import path

from apps.ayuda.views import (
    AyudaClienteView,
    AyudaComenzandoView,
    AyudaIndexView,
    AyudaPanelRolView,
    AyudaPanelView,
    AyudaPortalView,
    AyudaPreguntasView,
    AyudaServiciosView,
)

app_name = 'ayuda'

urlpatterns = [
    path('', AyudaIndexView.as_view(), name='index'),
    path('comenzando/', AyudaComenzandoView.as_view(), name='comenzando'),
    path('portal/', AyudaPortalView.as_view(), name='portal'),
    path('servicios/', AyudaServiciosView.as_view(), name='servicios'),
    path('cliente/', AyudaClienteView.as_view(), name='cliente'),
    path('preguntas/', AyudaPreguntasView.as_view(), name='preguntas'),
    path('panel/', AyudaPanelView.as_view(), name='panel'),
    path('panel/<slug:role>/', AyudaPanelRolView.as_view(), name='panel_rol'),
]
