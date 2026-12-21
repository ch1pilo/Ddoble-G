"""Favicon: el de la marca por defecto y el logo de la tienda si hay uno subido."""
from django.contrib.staticfiles.views import serve
from django.test import RequestFactory, TestCase
from django.urls import reverse

from catalogos.models import Configuracion
from nucleo.pruebas import usuario


class FaviconTests(TestCase):
    def test_entrar_y_pantalla_interna_traen_el_icono_y_el_color(self):
        entrar = self.client.get(reverse('cuentas:entrar')).content.decode()
        self.assertIn('<link rel="icon" href="/static/img/favicon.svg" type="image/svg+xml">', entrar)
        self.assertIn('apple-touch-icon', entrar)
        self.assertIn('<meta name="theme-color" content="#432817">', entrar)
        self.client.force_login(usuario('georgina', 'Administrador'))
        interna = self.client.get(reverse('facturas:lista')).content.decode()
        self.assertIn('<link rel="icon" href="/static/img/favicon.svg"', interna)
        self.assertIn('content="#432817"', interna)

    def test_los_archivos_estaticos_responden_200(self):
        for ruta in ['img/favicon.svg', 'img/apple-touch-icon.png']:
            r = serve(RequestFactory().get('/static/' + ruta), ruta, insecure=True)
            self.assertEqual(r.status_code, 200, ruta)

    def test_el_logo_subido_de_la_tienda_es_el_favicon(self):
        Configuracion.objects.update_or_create(clave='logo_tienda', defaults={'valor': 'tienda/logo-abc.webp'})
        html = self.client.get(reverse('cuentas:entrar')).content.decode()
        self.assertIn('<link rel="icon" href="/media/tienda/logo-abc.webp" type="image/webp">', html)
        self.assertNotIn('favicon.svg', html)
