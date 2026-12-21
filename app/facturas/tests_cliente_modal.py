"""Nuevo cliente desde Nueva factura (modal HTMX): reutiliza el formulario y la validación de clientes."""
import json

from django.urls import reverse

from bitacora.models import Bitacora
from catalogos.models import Pais, PrefijoTelefono, Zona
from clientes.models import Cliente
from nucleo.pruebas import grupo_con, usuario

from . import servicios
from .models import Factura
from .tests import Base, D, items

HTMX = {'HTTP_HX_REQUEST': 'true'}


class ClienteModalTests(Base):
    def setUp(self):
        super().setUp()
        self.url = reverse('clientes:nuevo_desde_factura')
        self.client.force_login(self.admin)
        pais = Pais.objects.get(codigo='+58')
        self.post = {'nombre': 'Lucía', 'apellido': 'Mora', 'pais': pais.pk, 'numero': '6123456',
                     'prefijo_telefono': PrefijoTelefono.objects.get(pais=pais, codigo='424').pk,
                     'zona': Zona.objects.get(nombre='Maracaibo').pk}

    def test_get_abre_el_formulario_en_modal(self):
        html = self.client.get(self.url, **HTMX).content.decode()
        self.assertIn('aria-modal="true"', html)
        self.assertIn('name="numero"', html)

    def test_alta_devuelve_la_orden_de_elegir_al_cliente(self):
        r = self.client.post(self.url, self.post, **HTMX)
        self.assertEqual(r.status_code, 200)
        c = Cliente.objects.get(nombre='Lucía')
        self.assertEqual(json.loads(r['HX-Trigger'])['cliente-creado']['id'], c.pk)
        self.assertEqual(r['HX-Reswap'], 'none')
        self.assertTrue(Bitacora.objects.filter(registro_id=c.pk, accion='crear', usuario=self.admin).exists())

    def test_sin_permiso_403_y_no_crea(self):
        sin = usuario('lectora', grupo_con('Lectora', 'facturas.add_factura'))
        self.client.force_login(sin)
        self.assertEqual(self.client.get(self.url, **HTMX).status_code, 403)
        self.assertEqual(self.client.post(self.url, self.post, **HTMX).status_code, 403)
        self.assertFalse(Cliente.objects.filter(nombre='Lucía').exists())

    def test_telefono_duplicado_muestra_error_y_ofrece_usarlo(self):
        self.client.post(self.url, self.post, **HTMX)
        existente = Cliente.objects.get(nombre='Lucía')
        r = self.client.post(self.url, {**self.post, 'nombre': 'Otra'}, **HTMX)
        html = r.content.decode()
        self.assertNotIn('HX-Trigger', r)
        self.assertIn('Este teléfono ya es de', html)
        self.assertIn('Usar este cliente', html)
        self.assertIn(f'"cliente": {existente.pk}', html)
        self.assertIn('value="Otra"', html)  # no pierde lo escrito
        self.assertEqual(Cliente.objects.count(), 2)  # el de la prueba base + Lucía

    def test_el_boton_solo_sale_con_permiso(self):
        self.assertIn(self.url, self.client.get(reverse('facturas:nueva')).content.decode())
        sin = usuario('lectora', grupo_con('Lectora', 'facturas.add_factura', 'facturas.view_factura'))
        self.client.force_login(sin)
        self.assertNotIn(self.url, self.client.get(reverse('facturas:nueva')).content.decode())

    def test_borrador_se_guarda_con_el_cliente_creado(self):
        self.client.post(self.url, self.post, **HTMX)
        c = Cliente.objects.get(nombre='Lucía')
        r = self.client.post(reverse('facturas:nueva'), {'cliente': c.pk, 'categoria': self.shein.pk, 'desc': ['Blusa'], 'cant': ['1'],
                                                         'precio': ['10'], 'descuento_tipo': 'porcentaje', 'descuento_valor': '0',
                                                         'envio': '0', 'accion': 'borrador'})
        self.assertEqual(r.status_code, 302, r.content[:300])
        self.assertEqual(Factura.objects.filter(cliente=c).count(), 1)
