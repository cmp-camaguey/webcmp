from django.urls import path

from apps.ayuda.views import (
    AyudaComenzandoView,
    AyudaIndexView,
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
    path('panel/', AyudaPanelView.as_view(), name='panel'),
    path('servicios/', AyudaServiciosView.as_view(), name='servicios'),
    path('preguntas/', AyudaPreguntasView.as_view(), name='preguntas'),
]
