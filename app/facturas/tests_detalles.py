"""Detalles visuales: tasa sin palabra repetida, descuento 0 sin signo menos, logo de la tienda en entrar y encabezado."""
from django.test import TestCase
from django.urls import reverse

from catalogos.models import Configuracion

from .tests import Base, D, items, nueva_tasa

LOGO = 'tienda/logo-prueba123.webp'


class TasaSinRepetirTests(Base):
    def test_resumen_de_nueva_factura_no_repite_tasa(self):
        nueva_tasa('1200.0000', 'propia')
        Configuracion.objects.update_or_create(clave='fuente_tasa', defaults={'valor': 'propia'})
        self.client.force_login(self.admin)
        html = self.client.get(reverse('facturas:nueva')).content.decode()
        self.assertNotIn('Tasa Tasa', html)
        self.assertIn('Tasa propia 1.200,0000', html)

    def test_con_bcv_dolar_lee_tasa_bcv_dolar(self):
        self.client.force_login(self.admin)
        html = self.client.get(reverse('facturas:nueva')).content.decode()
        self.assertIn('Tasa BCV dólar 42,0000', html)


class DescuentoCeroTests(Base):
    def test_resumen_con_descuento_cero_no_lleva_menos(self):
        self.client.force_login(self.admin)
        html = self.client.get(reverse('facturas:nueva')).content.decode()
        self.assertNotIn('−0,00', html)
        self.assertIn('<b>0,00 $</b>', html)

    def test_detalle_y_comprobante_con_descuento_cero(self):
        f = self.emitida(descuento_valor=D('0'))
        self.client.force_login(self.admin)
        detalle = self.client.get(reverse('facturas:detalle', args=[f.pk])).content.decode()
        self.assertNotIn('−0,00', detalle)
        self.assertIn('Descuento', detalle)
        comp = self.client.get(reverse('facturas:comprobante', args=[f.pk])).content.decode()
        self.assertNotIn('−0,00', comp)
        self.assertNotIn('Descuento', comp)

    def test_con_descuento_real_sigue_el_menos(self):
        f = self.emitida()  # 10 %
        self.client.force_login(self.admin)
        self.assertIn('−18,85 $', self.client.get(reverse('facturas:detalle', args=[f.pk])).content.decode())
        self.assertIn('−18,85 $', self.client.get(reverse('facturas:comprobante', args=[f.pk])).content.decode())


class LogoEnMarcaTests(Base):
    def test_sin_logo_queda_la_mariposa(self):
        self.client.force_login(self.admin)
        html = self.client.get(reverse('facturas:lista')).content.decode()
        self.assertIn('LOGO PROVISIONAL', html)
        self.assertNotIn('class="logo-marca"', html)

    def test_con_logo_el_menu_y_el_encabezado_lo_usan(self):
        Configuracion.objects.update_or_create(clave='logo_tienda', defaults={'valor': LOGO})
        self.client.force_login(self.admin)
        html = self.client.get(reverse('facturas:lista')).content.decode()
        self.assertGreaterEqual(html.count(f'<img class="logo-marca" src="/media/{LOGO}"'), 2)  # menú lateral + encabezado
        self.assertNotIn('LOGO PROVISIONAL', html)

    def test_pantalla_de_entrar(self):
        html = self.client.get(reverse('cuentas:entrar')).content.decode()
        self.assertIn('LOGO PROVISIONAL', html)
        Configuracion.objects.update_or_create(clave='logo_tienda', defaults={'valor': LOGO})
        html = self.client.get(reverse('cuentas:entrar')).content.decode()
        self.assertIn(f'<img class="logo-entrar" src="/media/{LOGO}"', html)
        self.assertNotIn('LOGO PROVISIONAL', html)
        self.assertNotIn('collection</p>', html)
