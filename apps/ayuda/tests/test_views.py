from django.test import TestCase
from django.urls import reverse


class AyudaViewsTest(TestCase):
    """Cada vista de la guía de usuario responde 200 y usa su template."""

    def test_index(self):
        response = self.client.get(reverse('ayuda:index'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'pages/ayuda/index.html')

    def test_comenzando(self):
        response = self.client.get(reverse('ayuda:comenzando'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'pages/ayuda/comenzando.html')

    def test_portal(self):
        response = self.client.get(reverse('ayuda:portal'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'pages/ayuda/portal.html')

    def test_panel(self):
        response = self.client.get(reverse('ayuda:panel'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'pages/ayuda/panel.html')

    def test_servicios(self):
        response = self.client.get(reverse('ayuda:servicios'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'pages/ayuda/servicios.html')

    def test_preguntas(self):
        response = self.client.get(reverse('ayuda:preguntas'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'pages/ayuda/preguntas.html')
