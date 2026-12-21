"""Detalle de factura: quién la creó y quién registró cada abono (pedido de Georgina)."""
from django.urls import reverse

from catalogos.models import FormaPago
from nucleo.pruebas import grupo_con, usuario

from . import servicios
from .tests import Base, D


class ResponsablesTests(Base):
    def test_el_detalle_muestra_quien_creo_y_quien_registro_cada_abono(self):
        self.admin.first_name, self.admin.last_name = 'Georgina', 'Urdaneta'
        self.admin.save()
        f = self.emitida()
        asesora = usuario('maria', grupo_con('Asesora', 'facturas.registrar_abono', 'facturas.view_factura'))
        asesora.first_name = 'María'
        asesora.save()
        servicios.registrar_abono(asesora, f, {'moneda': 'USD', 'monto': D('5.00'),
                                               'forma_pago': FormaPago.objects.get(nombre='Zelle'), 'referencia': '77'})
        self.client.force_login(self.admin)
        html = self.client.get(reverse('facturas:detalle', args=[f.pk])).content.decode()
        self.assertIn('Creada por Georgina Urdaneta', html)
        self.assertIn('Registró María', html)
