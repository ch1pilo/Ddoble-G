"""El logo de la tienda no debe salir gigante aunque el navegador tenga un CSS viejo guardado."""
from django.test import TestCase
from django.urls import reverse

from catalogos.models import Configuracion
from config.estaticos import almacen_estaticos
from nucleo.pruebas import usuario


class LogoTamanoTests(TestCase):
    def test_el_logo_de_la_barra_trae_su_alto_en_el_html(self):
        Configuracion.objects.update_or_create(clave='logo_tienda', defaults={'valor': 'tienda/logo-abc.webp'})
        self.client.force_login(usuario('georgina', 'Administrador'))
        html = self.client.get(reverse('facturas:lista')).content.decode()
        self.assertIn('class="logo-marca"', html)
        self.assertIn('height="32"', html)


class AlmacenEstaticosTests(TestCase):
    def test_en_produccion_los_estaticos_llevan_huella_en_el_nombre(self):
        self.assertEqual(almacen_estaticos(debug=False),
                         'django.contrib.staticfiles.storage.ManifestStaticFilesStorage')

    def test_en_local_se_sirven_sin_huella(self):
        self.assertEqual(almacen_estaticos(debug=True),
                         'django.contrib.staticfiles.storage.StaticFilesStorage')
