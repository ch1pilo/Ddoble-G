"""Comprobante: «Monto restante para cuando llegue tu pedido» con el saldo, automático (pedido de Georgina)."""
from django.urls import reverse

from catalogos.models import Configuracion, FormaPago
from nucleo.templatetags.formato import dolar

from . import comprobante, servicios
from .tests import Base, D, items


class MontoRestanteTests(Base):
    def setUp(self):
        super().setUp()
        self.f = self.emitida(items=items(('Vestido', 1, '43.00')), envio=D('4.00'))
        self.client.force_login(self.admin)
        self.url = reverse('facturas:comprobante', args=[self.f.pk])

    def abonar(self, monto):
        servicios.registrar_abono(self.admin, self.f, {'moneda': 'USD', 'monto': D(monto),
                                                       'forma_pago': FormaPago.objects.get(nombre='Zelle'), 'referencia': '1234'})
        self.f.refresh_from_db()

    def test_con_saldo_sale_en_el_comprobante_y_en_el_mensaje(self):
        self.abonar('10.00')
        esperado = f'Monto restante para cuando llegue tu pedido: {dolar(self.f.saldo)}'
        self.assertIn(esperado, self.client.get(self.url).content.decode())
        self.assertIn(esperado, comprobante.datos(self.f)['texto'])

    def test_pagada_no_lo_muestra(self):
        self.abonar(str(self.f.saldo))
        self.assertNotIn('Monto restante', self.client.get(self.url).content.decode())
        self.assertNotIn('Monto restante', comprobante.datos(self.f)['texto'])

    def test_la_frase_la_define_la_tienda_desde_ajustes(self):
        Configuracion.objects.update_or_create(clave='texto_saldo', defaults={'valor': 'Pendiente al retirar'})
        self.assertIn(f'Pendiente al retirar: {dolar(self.f.saldo)}', comprobante.datos(self.f)['texto'])

    def test_ajustes_muestra_el_campo_de_la_frase(self):
        html = self.client.get(reverse('ajustes:comprobante')).content.decode()
        self.assertIn('name="texto_saldo"', html)
