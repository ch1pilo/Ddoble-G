"""Numeración automática anual: el contador es por tienda y por año; cada 1 de enero la primera automática vuelve a ser 01.

Las manuales (antes de la fecha de corte) no tocan el contador. Para «viajar» de año se simula el día con un mock de
`timezone.localdate` (sin librerías nuevas).
"""
import importlib
from datetime import date
from unittest import mock

from django.apps import apps as apps_reales
from django.db import IntegrityError, transaction
from django.urls import reverse

from catalogos.models import Categoria, ContadorFactura

from . import servicios
from .models import Factura
from .tests import Base, D, items
from .tests_numeracion_manual import ManualBase


def en(dia):
    """Hace que «hoy» (zona local) sea `dia` dentro del bloque with."""
    return mock.patch('django.utils.timezone.localdate', return_value=dia)


class NumeracionAnualTests(Base):
    def test_dos_facturas_en_2027_son_s01_y_s02(self):
        with en(date(2027, 3, 5)):
            a, b = self.emitida(), self.emitida()
        self.assertEqual((a.codigo, a.numero, a.anio), ('S01', 1, 2027))
        self.assertEqual((b.codigo, b.numero, b.anio), ('S02', 2, 2027))
        self.assertEqual(ContadorFactura.objects.get(categoria=self.shein, anio=2027).ultimo_numero, 2)

    def test_la_primera_de_2028_vuelve_a_ser_s01(self):
        with en(date(2027, 12, 31)):
            self.emitida()
            ultima27 = self.emitida()
        with en(date(2028, 1, 1)):
            primera28 = self.emitida()
            segunda28 = self.emitida()
        self.assertEqual((ultima27.codigo, ultima27.anio), ('S02', 2027))
        self.assertEqual((primera28.codigo, primera28.numero, primera28.anio), ('S01', 1, 2028))
        self.assertEqual(segunda28.codigo, 'S02')
        # el año de 2027 no se movió
        self.assertEqual(ContadorFactura.objects.get(categoria=self.shein, anio=2027).ultimo_numero, 2)
        self.assertEqual(ContadorFactura.objects.get(categoria=self.shein, anio=2028).ultimo_numero, 2)

    def test_contadores_independientes_por_tienda(self):
        with en(date(2027, 6, 1)):
            s1, s2 = self.emitida(), self.emitida()
            t1 = self.emitida(categoria=self.temu)
            s3 = self.emitida()
        self.assertEqual([s1.codigo, s2.codigo, s3.codigo, t1.codigo], ['S01', 'S02', 'S03', 'T01'])

    def test_s01_de_2027_y_s01_de_2028_conviven_pero_no_dos_en_el_mismo_anio(self):
        with en(date(2027, 2, 1)):
            a = self.emitida()
        with en(date(2028, 2, 1)):
            b = self.emitida()
        self.assertEqual((a.codigo, b.codigo), ('S01', 'S01'))
        self.assertEqual(Factura.objects.filter(codigo='S01').count(), 2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Factura.objects.create(cliente=self.cliente, categoria=self.shein, tipo='factura', numero=1, anio=2027, creada_por=self.admin)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Factura.objects.create(cliente=self.cliente, categoria=self.shein, tipo='factura', numero=1, anio=2028, creada_por=self.admin)

    def test_anular_no_libera_el_numero_del_anio(self):
        with en(date(2027, 5, 1)):
            a = self.emitida()
            servicios.anular(self.admin, a, 'error')
            b = self.emitida()
        self.assertEqual((a.codigo, b.codigo), ('S01', 'S02'))

    def test_numero_y_anio_no_se_editan(self):
        self.assertFalse(Factura._meta.get_field('anio').editable)
        self.assertFalse(Factura._meta.get_field('numero').editable)

    def test_contador_no_se_duplica_por_tienda_y_anio(self):
        ContadorFactura.objects.create(categoria=self.shein, anio=2030, ultimo_numero=3)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ContadorFactura.objects.create(categoria=self.shein, anio=2030, ultimo_numero=9)

    def test_codigo_con_anio_y_buscador_encuentra_todos_los_anios(self):
        with en(date(2027, 2, 1)):
            a = self.emitida()
        with en(date(2028, 2, 1)):
            b = self.emitida()
        self.assertEqual(a.codigo_con_anio, 'S01 · 2027')
        self.assertEqual(b.codigo_con_anio, 'S01 · 2028')
        from . import consultas
        encontradas = consultas.buscar(Factura.objects.all(), {'q': 'S01'}) if hasattr(consultas, 'buscar') else None
        if encontradas is not None:
            self.assertEqual(set(encontradas), {a, b})
        self.assertEqual(Factura.objects.filter(codigo__icontains='S01').count(), 2)

    def test_detalle_y_comprobante_muestran_codigo_con_anio(self):
        with en(date(2027, 2, 1)):
            f = self.emitida()
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse('facturas:detalle', args=[f.pk])), 'S01 · 2027')
        self.assertContains(self.client.get(reverse('facturas:comprobante', args=[f.pk])), 'S01 · 2027')

    def test_pantalla_tiendas_del_anio_en_curso(self):
        self.client.force_login(self.admin)
        with en(date(2027, 4, 1)):
            r = self.client.get('/ajustes/tiendas/')
            self.assertContains(r, 'Aún no hay facturas en 2027 · próxima S01')
            for _ in range(13):
                self.emitida()
            r = self.client.get('/ajustes/tiendas/')
            self.assertContains(r, 'Última de 2027: S13 · próxima S14')
        with en(date(2028, 1, 2)):
            self.assertContains(self.client.get('/ajustes/tiendas/'), 'Aún no hay facturas en 2028 · próxima S01')

    def test_formulario_anuncia_el_proximo_del_anio_en_curso(self):
        self.client.force_login(self.admin)
        with en(date(2027, 4, 1)):
            self.emitida()
            r = self.client.get(reverse('facturas:nueva'))
        self.assertContains(r, 'Se asignará el número S02')
        with en(date(2028, 4, 1)):
            r = self.client.get(reverse('facturas:nueva'))
        self.assertContains(r, 'Se asignará el número S01')


class NumeracionAnualManualTests(ManualBase):
    def test_manuales_no_mueven_el_contador_ni_tienen_anio(self):
        f = self.manual(codigo='S-1')
        self.manual(codigo='S-2')
        self.assertIsNone(f.anio)
        self.assertEqual(ContadorFactura.objects.count(), 0)

    def test_primera_automatica_es_01_aunque_haya_manuales(self):
        self.manual(codigo='S01')
        self.manual(codigo='S02')
        with en(date(2027, 1, 1)):
            from .tests_numeracion_manual import poner_corte
            poner_corte(date(2027, 1, 1))
            f = self.emitida()
        self.assertEqual((f.codigo, f.anio), ('S01', 2027))


class MigracionDatosTests(Base):
    def test_llena_anio_y_crea_contadores_con_el_maximo_por_tienda_y_anio(self):
        mod = importlib.import_module('facturas.migrations.0005_numeracion_anual')
        def cruda(cat, numero, fecha, numeracion='automatica'):
            f = Factura.objects.create(cliente=self.cliente, categoria=cat, tipo='factura', numero=numero, numeracion=numeracion,
                                       codigo=f'{cat.prefijo}{numero:02d}' if numero else 'LIBRE', fecha_factura=fecha, anio=None,
                                       creada_por=self.admin)
            return f
        a = cruda(self.shein, 1, date(2026, 11, 3))
        b = cruda(self.shein, 2, date(2026, 12, 3))
        c = cruda(self.shein, 3, date(2027, 1, 3))
        d = cruda(self.temu, 1, date(2026, 12, 9))
        m = cruda(self.shein, None, date(2025, 1, 1), numeracion='manual')
        ContadorFactura.objects.all().delete()
        mod.llenar_anio_y_contadores(apps_reales, None)
        for f in (a, b, c, d, m):
            f.refresh_from_db()
        self.assertEqual([a.anio, b.anio, c.anio, d.anio, m.anio], [2026, 2026, 2027, 2026, None])
        cont = {(x.categoria_id, x.anio): x.ultimo_numero for x in ContadorFactura.objects.all()}
        self.assertEqual(cont, {(self.shein.pk, 2026): 2, (self.shein.pk, 2027): 3, (self.temu.pk, 2026): 1})
