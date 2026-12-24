"""Asignación de vendedora responsable en facturas y cobros:
- Auto-asignada al usuario que crea la factura.
- Quien tenga `facturas.asignar_factura` puede elegirla al crear/editar o reasignarla desde el detalle (con bitácora).
- Todas las vendedoras con `facturas.view_factura` ven todas las facturas con la etiqueta de la asignada y filtro por vendedora / «Mis facturas».
"""
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from bitacora.models import Bitacora
from bitacora.servicios import ReglaNegocioError
from cuentas.catalogo_permisos import TODOS
from nucleo.pruebas import grupo_con, usuario

from . import servicios
from .tests import Base, D, items


class AsignacionVendedoraTests(Base):
    def setUp(self):
        super().setUp()
        self.admin.first_name = 'Georgina'
        self.admin.save()
        g_vend = grupo_con('Vendedora', 'facturas.view_factura', 'facturas.add_factura')
        self.lucila = usuario('lucila', g_vend)
        self.lucila.first_name, self.lucila.last_name = 'Lucila', 'Mejía'
        self.lucila.save()
        self.maria = usuario('maria', g_vend)
        self.maria.first_name = 'María'
        self.maria.save()

    def test_se_auto_asigna_a_quien_crea_la_factura(self):
        b = servicios.crear_borrador(self.lucila, self.datos())
        self.assertEqual(b.asignada_a, self.lucila)
        self.assertEqual(b.nombre_asignada, 'Lucila Mejía')

    def test_sin_permiso_asignar_no_puede_crear_a_nombre_de_otra_ni_reasignar(self):
        b = servicios.crear_borrador(self.lucila, self.datos(asignada_a=self.maria))
        self.assertEqual(b.asignada_a, self.lucila)  # ignora asignada_a si no tiene permiso

        f = servicios.convertir(self.admin, b)
        with self.assertRaises(PermissionDenied):
            servicios.asignar_vendedora(self.lucila, f, self.maria)

        self.client.force_login(self.lucila)
        self.assertEqual(self.client.post(reverse('facturas:asignar', args=[f.pk]), {'vendedora': self.maria.pk}).status_code, 403)
        html_det = self.client.get(reverse('facturas:detalle', args=[f.pk])).content.decode()
        self.assertIn('Lucila Mejía', html_det)
        self.assertNotIn('panel-asignar', html_det)

    def test_georgina_puede_asignar_al_crear_y_reasignar_en_detalle_con_bitacora(self):
        b = servicios.crear_borrador(self.admin, self.datos(asignada_a=self.lucila))
        f = servicios.convertir(self.admin, b)
        self.assertEqual(f.asignada_a, self.lucila)

        self.client.force_login(self.admin)
        r = self.client.post(reverse('facturas:asignar', args=[f.pk]), {'vendedora': self.maria.pk})
        self.assertRedirects(r, reverse('facturas:detalle', args=[f.pk]))
        f.refresh_from_db()
        self.assertEqual(f.asignada_a, self.maria)

        entrada = Bitacora.objects.filter(tabla='facturas_factura', registro_id=f.pk, accion='editar').first()
        self.assertIsNotNone(entrada)
        self.assertEqual(entrada.antes['asignada_a_id'], self.lucila.pk)
        self.assertEqual(entrada.despues['asignada_a_id'], self.maria.pk)
        self.assertIn('María', entrada.motivo)

        # La pantalla de bitácora traduce asignada_a_id a nombres reales
        html_bit = self.client.get(reverse('ajustes:bitacora')).content.decode()
        self.assertIn('Vendedora asignada', html_bit)
        self.assertIn('Lucila Mejía', html_bit)
        self.assertIn('María', html_bit)

    def test_no_acepta_vendedora_desactivada_ni_factura_anulada(self):
        f = self.emitida()
        self.maria.is_active = False
        self.maria.save()
        with self.assertRaises(ReglaNegocioError):
            servicios.asignar_vendedora(self.admin, f, self.maria)

        servicios.anular(self.admin, f, 'cancelada')
        with self.assertRaises(ReglaNegocioError):
            servicios.asignar_vendedora(self.admin, f, self.lucila)

    def test_todas_ven_todas_las_facturas_y_filtran_por_vendedora_o_mis_facturas(self):
        f_lucila = servicios.convertir(self.admin, servicios.crear_borrador(self.admin, self.datos(asignada_a=self.lucila)))
        f_maria = servicios.convertir(self.admin, servicios.crear_borrador(self.admin, self.datos(
            asignada_a=self.maria, items=items(('Falda', 1, '30.00')))))

        self.client.force_login(self.lucila)
        # Por defecto ve todas con sus nombres
        r_todas = self.client.get(reverse('facturas:lista'))
        codigos_todas = sorted(f.codigo for _, fs in r_todas.context['grupos'] for f in fs)
        self.assertEqual(codigos_todas, sorted([f_lucila.codigo, f_maria.codigo]))
        html_todas = r_todas.content.decode()
        self.assertIn('Lucila Mejía', html_todas)
        self.assertIn('María', html_todas)

        # Filtro «Mis facturas»
        r_mias = self.client.get(reverse('facturas:lista'), {'vendedora': 'mias'})
        self.assertEqual([f.codigo for _, fs in r_mias.context['grupos'] for f in fs], [f_lucila.codigo])

        # Filtro por vendedora específica
        r_maria = self.client.get(reverse('facturas:lista'), {'vendedora': self.maria.pk})
        self.assertEqual([f.codigo for _, fs in r_maria.context['grupos'] for f in fs], [f_maria.codigo])

    def test_permiso_en_catalogo_de_grupos(self):
        self.assertIn('facturas.asignar_factura', TODOS)
        self.client.force_login(self.admin)
        html = self.client.get('/ajustes/grupos/nuevo/').content.decode()
        self.assertIn('facturas.asignar_factura', html)
        self.assertIn('Asignar a vendedora', html)
