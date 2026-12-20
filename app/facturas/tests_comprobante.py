"""HU-07 Comprobante: permiso, contenido correcto y nombre de archivo."""
from django.urls import reverse

from catalogos.models import Configuracion, FormaPago
from nucleo.pruebas import grupo_con, usuario

from . import comprobante, servicios
from .tests import Base, D, items


class ComprobanteTests(Base):
    def setUp(self):
        super().setUp()
        self.f = self.emitida(items=items(('Vestido midi floral', 1, '62.00'), ('Set de pijama', 2, '28.50')),
                              descuento_valor=D('5'), envio=D('34.40'))  # subtotal 119, desc 5,95, total 147,45
        for clave, valor in [('nombre_tienda', 'Doble G collection'), ('telefono_tienda', '+584125512830'),
                             ('direccion_tienda', 'Maracaibo, Zulia'), ('rif_tienda', 'J-12345678-9'), ('nota_pie', 'Gracias por elegirnos')]:
            Configuracion.objects.update_or_create(clave=clave, defaults={'valor': valor})
        self.client.force_login(self.admin)
        self.url = reverse('facturas:comprobante', args=[self.f.pk])

    def abono(self, moneda, monto, forma, ref):
        return servicios.registrar_abono(self.admin, self.f, {'moneda': moneda, 'monto': D(monto),
                                                              'forma_pago': FormaPago.objects.get(nombre=forma), 'referencia': ref})

    def test_responde_200_con_permiso_y_403_sin_el(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)
        sin = usuario('lectora', grupo_con('Lectora', 'facturas.view_factura'))
        self.client.force_login(sin)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_contiene_los_totales_correctos(self):
        self.abono('USD', '50.00', 'Zelle', '004512')
        self.abono('VES', '2100.00', 'Pago móvil', '004890')  # 2100 / 42 = 50,00 $
        html = self.client.get(self.url).content.decode()
        for esperado in ['Factura N.º', self.f.codigo, '119,00 $', '5,95 $', '34,40 $', '147,45 $',
                         f'Bs {self.f.total_bs:,.2f}'.replace(',', '\0').replace('.', ',').replace('\0', '.'),
                         '42,0000', 'Ref. 004512', 'Ref. 004890', 'Zelle', 'Pago móvil', 'Bs 2.100,00', '47,45 $',
                         'Andrea Camargo', '+58 412-5512830', 'Doble G collection', 'Maracaibo, Zulia', 'J-12345678-9',
                         'Gracias por elegirnos', 'Vestido midi floral']:
            self.assertIn(esperado, html, esperado)
        self.assertNotIn('COTIZACIÓN', html)

    def test_los_abonos_anulados_no_salen_y_el_saldo_coincide_con_el_detalle(self):
        a = self.abono('USD', '20.00', 'Zelle', 'ANULADA9')
        servicios.anular_abono(self.admin, a, 'error')
        self.abono('USD', '30.00', 'Zelle', 'VIGENTE1')
        html = self.client.get(self.url).content.decode()
        self.assertNotIn('ANULADA9', html)
        self.assertIn('VIGENTE1', html)
        self.assertIn('117,45 $', html)  # saldo = 147,45 - 30
        self.f.refresh_from_db()
        self.assertEqual(self.f.saldo, D('117.45'))

    def test_sin_datos_bancarios_para_cobrar(self):
        html = self.client.get(self.url).content.decode().lower()
        for palabra in ['cuenta bancaria', 'n.º de cuenta', 'iban', 'titular']:
            self.assertNotIn(palabra, html)

    def test_borrador_es_cotizacion_sin_numero(self):
        b = self.borrador()
        r = self.client.get(reverse('facturas:comprobante', args=[b.pk]))
        self.assertContains(r, 'COTIZACIÓN')
        self.assertNotContains(r, 'Factura N.º')
        self.assertEqual(comprobante.nombre_archivo(b), 'Cotizacion-Andrea-Camargo')

    def test_anulada_no_tiene_comprobante(self):
        servicios.anular(self.admin, self.f, 'cancelada')
        r = self.client.get(self.url)
        self.assertRedirects(r, reverse('facturas:detalle', args=[self.f.pk]))

    def test_nombre_de_archivo_y_whatsapp(self):
        self.assertEqual(comprobante.nombre_archivo(self.f), f'Factura-{self.f.codigo}-Andrea-Camargo')
        html = self.client.get(self.url).content.decode()
        self.assertIn('data-whatsapp="584125512830"', html)
        self.assertIn(f'data-archivo="Factura-{self.f.codigo}-Andrea-Camargo"', html)

    def test_scripts_con_version_fija(self):
        html = self.client.get(self.url).content.decode()
        self.assertRegex(html, r'html-to-image/\d+\.\d+\.\d+/')
        self.assertRegex(html, r'jspdf/\d+\.\d+\.\d+/')

    def test_el_detalle_enlaza_el_comprobante_solo_con_permiso(self):
        detalle = reverse('facturas:detalle', args=[self.f.pk])
        self.assertContains(self.client.get(detalle), self.url)
        sin = usuario('lectora', grupo_con('Lectora', 'facturas.view_factura'))
        self.client.force_login(sin)
        self.assertNotContains(self.client.get(detalle), self.url)
