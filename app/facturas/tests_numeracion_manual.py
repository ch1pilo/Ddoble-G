"""Numeración manual: facturas que ya existían en el control de la dueña, con su número, su fecha y la tasa de ese día.

Hasta la fecha de corte (Configuracion `numeracion_automatica_desde`) se escribe a mano; desde el corte el sistema numera solo.
Las fechas de las pruebas son relativas a hoy para que no dependan del día en que se corran.
"""
from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from bitacora.models import Bitacora
from bitacora.servicios import ReglaNegocioError
from catalogos.models import Categoria, Configuracion, ContadorFactura, FormaPago
from tasas.models import TasaCambio

from . import consultas, servicios
from .models import Abono, Factura
from .tests import Base, D, items, nueva_tasa

CLAVE = 'numeracion_automatica_desde'


def hoy():
    return timezone.localdate()


def poner_corte(fecha):
    Configuracion.objects.update_or_create(clave=CLAVE, defaults={'valor': fecha.isoformat()})


def tasa_de(fecha, valor, fuente='bcv_usd'):
    return TasaCambio.objects.create(fuente=fuente, valor=D(valor), fecha=fecha, consultada=timezone.now())


class ManualBase(Base):
    def setUp(self):
        super().setUp()
        self.corte = hoy() + timedelta(days=30)  # hoy todavía es «antes del corte»
        poner_corte(self.corte)
        self.vieja = hoy() - timedelta(days=40)

    def manual(self, codigo='S-0815', fecha=None, tasa='41,5', categoria=None, **extra):
        d = self.borrador(**({'categoria': categoria} if categoria else {}), **extra)
        return servicios.convertir(self.admin, d, {'codigo': codigo, 'fecha': fecha or self.vieja, 'tasa': tasa})


class ConvertirManualTests(ManualBase):
    def test_guarda_codigo_libre_fecha_original_y_no_mueve_el_contador(self):
        f = self.manual(codigo='  S-0815 ')
        self.assertEqual((f.tipo, f.numeracion, f.codigo, f.numero), ('factura', 'manual', 'S-0815', None))
        self.assertEqual(f.fecha_factura, self.vieja)
        self.assertEqual(f.fecha, self.vieja)
        self.assertFalse(ContadorFactura.objects.filter(categoria=self.shein).exists())
        self.assertIsNotNone(f.estado_pedido)
        self.assertEqual(f.estado_pago, 'pendiente')

    def test_no_fuerza_la_letra_de_la_tienda(self):
        self.assertEqual(self.manual(codigo='0815/B').codigo, '0815/B')

    def test_codigo_obligatorio_y_maximo_30(self):
        for malo in ['', '   ', 'x' * 31]:
            with self.assertRaises(ReglaNegocioError, msg=repr(malo)):
                self.manual(codigo=malo)
        self.assertEqual(self.manual(codigo='x' * 30).codigo, 'x' * 30)

    def test_fecha_obligatoria_no_futura_y_anterior_al_corte(self):
        for mala in [hoy() + timedelta(days=1), self.corte, self.corte + timedelta(days=3)]:
            d = self.borrador()
            with self.assertRaises(ReglaNegocioError, msg=str(mala)):
                servicios.convertir(self.admin, d, {'codigo': 'S-1', 'fecha': mala, 'tasa': '40'})
        d = self.borrador()
        with self.assertRaises(ReglaNegocioError):  # antes del corte y sin fecha
            servicios.convertir(self.admin, d, {'codigo': 'S-1', 'fecha': None, 'tasa': '40'})
        with self.assertRaises(ReglaNegocioError):  # sin datos manuales
            servicios.convertir(self.admin, d)
        d.refresh_from_db()
        self.assertTrue(d.es_borrador)

    def test_hoy_antes_del_corte_es_valida(self):
        f = self.manual(fecha=hoy())
        self.assertEqual(f.fecha_factura, hoy())

    def test_duplicado_en_la_misma_tienda_da_error_incluso_anulado(self):
        a = self.manual(codigo='S-0815')
        with self.assertRaises(ReglaNegocioError):
            self.manual(codigo='S-0815')
        with self.assertRaises(ReglaNegocioError):
            self.manual(codigo='s-0815')  # mayúsculas y minúsculas son el mismo número
        servicios.anular(self.admin, a, 'error de captura')
        with self.assertRaises(ReglaNegocioError):
            self.manual(codigo='S-0815')  # un número anulado no se reutiliza
        self.assertEqual(Factura.objects.filter(tipo='factura').count(), 1)

    def test_mismo_codigo_en_otra_tienda_se_permite(self):
        self.manual(codigo='0815')
        otra = self.manual(codigo='0815', categoria=self.temu)
        self.assertEqual(otra.categoria, self.temu)

    def test_manual_y_automatica_con_el_mismo_texto_conviven(self):
        self.manual(codigo='S01')
        poner_corte(hoy())  # desde hoy numera solo
        auto = self.emitida()
        self.assertEqual((auto.numeracion, auto.numero, auto.codigo), ('automatica', 1, 'S01'))
        self.assertEqual(Factura.objects.filter(codigo='S01').count(), 2)

    def test_desde_el_corte_numera_solo_con_01_aunque_existan_manuales(self):
        self.manual(codigo='S01')
        self.manual(codigo='S02')
        poner_corte(hoy() - timedelta(days=1))
        f = self.emitida()
        self.assertEqual((f.numeracion, f.numero, f.codigo, f.fecha_factura), ('automatica', 1, 'S01', hoy()))
        self.assertEqual(self.emitida().codigo, 'S02')
        self.assertEqual(ContadorFactura.objects.get(categoria=self.shein, anio=hoy().year).ultimo_numero, 2)

    def test_automatica_ignora_datos_manuales(self):
        poner_corte(hoy())
        d = self.borrador()
        f = servicios.convertir(self.admin, d, {'codigo': 'LIBRE', 'fecha': None, 'tasa': ''})
        self.assertEqual((f.numeracion, f.codigo, f.tasa_id), ('automatica', 'S01', self.tasa.pk))

    def test_cambiar_la_fecha_de_corte_cambia_el_comportamiento(self):
        d = self.borrador()
        with self.assertRaises(ReglaNegocioError):
            servicios.convertir(self.admin, d)  # antes del corte: hay que escribir el número
        self.client.force_login(self.admin)
        url = reverse('ajustes:comprobante')
        datos = {'nombre_tienda': 'Doble G', 'telefono_tienda': '+584125512830', 'numeracion_automatica_desde': (hoy() - timedelta(days=2)).isoformat()}
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(Configuracion.objects.get(clave=CLAVE).valor, (hoy() - timedelta(days=2)).isoformat())
        self.assertTrue(Bitacora.objects.filter(tabla='catalogos_configuracion', accion='editar', despues__valor=(hoy() - timedelta(days=2)).isoformat()).exists())
        self.assertEqual(servicios.convertir(self.admin, d).codigo, 'S01')

    def test_el_corte_aparece_en_ajustes(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse('ajustes:comprobante')), 'name="numeracion_automatica_desde"')

    def test_el_corte_por_defecto_es_1_de_enero_de_2027(self):
        from catalogos.tienda import fecha_corte_numeracion
        Configuracion.objects.filter(clave=CLAVE).delete()
        self.assertEqual(fecha_corte_numeracion(), date(2027, 1, 1))

    def test_las_manuales_cuentan_como_compras_para_el_aviso(self):
        self.assertEqual(servicios.aviso_descuento(self.cliente, self.shein)['compras'], 0)
        a = self.manual(codigo='S-1')
        b = self.manual(codigo='S-2')
        self.assertEqual((a.numero_compra, b.numero_compra), (1, 2))
        self.assertEqual(servicios.aviso_descuento(self.cliente, self.shein)['compras'], 2)
        servicios.anular(self.admin, b, 'duplicada')
        self.assertEqual(servicios.aviso_descuento(self.cliente, self.shein)['compras'], 1)

    def test_bitacora_registra_codigo_fecha_y_tasa(self):
        f = self.manual(codigo='S-0815', tasa='41,5')
        b = Bitacora.objects.filter(tabla='facturas_factura', registro_id=f.pk, accion='emitir').get()
        self.assertIn('S-0815', b.motivo)
        self.assertIn(self.vieja.isoformat(), b.motivo)
        self.assertIn('41.5', b.motivo)
        self.assertEqual(b.despues['codigo'], 'S-0815')

    def test_check_de_la_bd_exige_numero_o_codigo(self):
        f = self.manual()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Factura.objects.filter(pk=f.pk).update(codigo='')
        auto = self.emitida() if hoy() >= self.corte else None
        self.assertIsNone(auto)  # sin corte vencido no hay automáticas; la regla de las automáticas se prueba abajo

    def test_check_de_la_bd_automatica_exige_numero(self):
        poner_corte(hoy())
        f = self.emitida()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Factura.objects.filter(pk=f.pk).update(numero=None)


class TasaDeLaFacturaTests(ManualBase):
    def setUp(self):
        super().setUp()
        self.antes = tasa_de(self.vieja - timedelta(days=5), '39.0000')
        self.justo = tasa_de(self.vieja, '40.2500')
        self.despues = tasa_de(self.vieja + timedelta(days=3), '45.0000')
        self.propia_vieja = tasa_de(self.vieja, '99.0000', fuente='propia')  # otra fuente: no cuenta
        self.n_tasas = TasaCambio.objects.count()

    def test_propone_la_mas_reciente_hasta_esa_fecha(self):
        f = self.manual(tasa='')
        self.assertEqual((f.tasa_id, f.tasa_valor), (self.justo.pk, D('40.2500')))
        self.assertEqual(f.total_bs, D('193.65') * D('40.25') if False else servicios.total_en_bs(f.total, D('40.25')))
        g = self.manual(codigo='S-2', fecha=self.vieja + timedelta(days=2), tasa='')
        self.assertEqual(g.tasa_id, self.justo.pk)

    def test_la_escrita_manda_y_no_crea_filas_de_tasa(self):
        f = self.manual(tasa='41,5')
        self.assertEqual((f.tasa_id, f.tasa_valor, f.total_bs), (None, D('41.5000'), servicios.total_en_bs(f.total, D('41.5'))))
        self.assertEqual(TasaCambio.objects.count(), self.n_tasas)

    def test_si_no_hay_tasa_hasta_esa_fecha_la_pide(self):
        muy_vieja = self.vieja - timedelta(days=60)
        with self.assertRaises(ReglaNegocioError) as e:
            self.manual(fecha=muy_vieja, tasa='')
        self.assertIn('Tasa BCV de ese día', str(e.exception))
        f = self.manual(fecha=muy_vieja, tasa='36,1234')
        self.assertEqual((f.tasa_id, f.tasa_valor), (None, D('36.1234')))
        self.assertEqual(TasaCambio.objects.count(), self.n_tasas)

    def test_tasa_escrita_debe_ser_numero_mayor_que_cero(self):
        for mala in ['0', '-3', 'abc']:
            with self.assertRaises(ReglaNegocioError, msg=mala):
                self.manual(tasa=mala)

    def test_la_tasa_vigente_no_cambia(self):
        from tasas.servicios import tasa_vigente
        vigente = tasa_vigente().pk
        self.manual(tasa='41,5')
        self.assertEqual(tasa_vigente().pk, vigente)


class AbonoManualTests(ManualBase):
    def setUp(self):
        super().setUp()
        self.f = self.manual(items=items(('Vestido', 1, '100.00')), descuento_valor=D('0'), envio=D('0'), tasa='40')
        self.zelle = FormaPago.objects.get(nombre='Zelle')
        self.pagomovil = FormaPago.objects.get(nombre='Pago móvil')
        self.fecha_ab = self.vieja + timedelta(days=5)

    def abonar(self, **extra):
        datos = {'moneda': 'USD', 'monto': D('10.00'), 'forma_pago': self.zelle, 'referencia': 'r1', 'fecha': self.fecha_ab}
        datos.update(extra)
        return servicios.registrar_abono(self.admin, self.f, datos)

    def test_abono_en_dolares_con_fecha_original(self):
        a = self.abonar()
        self.assertEqual((a.fecha, a.monto_usd, a.tasa_valor), (self.fecha_ab, D('10.00'), None))
        self.f.refresh_from_db()
        self.assertEqual((self.f.pagado, self.f.saldo, self.f.estado_pago), (D('10.00'), D('90.00'), 'parcial'))

    def test_abono_en_bs_con_tasa_escrita_de_ese_dia(self):
        a = self.abonar(moneda='VES', monto=D('2000.00'), forma_pago=self.pagomovil, tasa='50')
        self.assertEqual((a.fecha, a.tasa_id, a.tasa_valor, a.monto_usd), (self.fecha_ab, None, D('50.0000'), D('40.00')))
        self.f.refresh_from_db()
        self.assertEqual(self.f.saldo, D('60.00'))

    def test_abono_en_bs_propone_la_tasa_registrada_hasta_esa_fecha(self):
        registrada = tasa_de(self.vieja + timedelta(days=2), '50.0000')
        tasa_de(self.vieja + timedelta(days=9), '99.0000')
        a = self.abonar(moneda='VES', monto=D('1000.00'), forma_pago=self.pagomovil)
        self.assertEqual((a.tasa_id, a.tasa_valor, a.monto_usd), (registrada.pk, D('50.0000'), D('20.00')))

    def test_abono_en_bs_sin_tasa_de_ese_dia_la_pide(self):
        with self.assertRaises(ReglaNegocioError) as e:
            self.abonar(moneda='VES', monto=D('1000.00'), forma_pago=self.pagomovil)
        self.assertIn('Tasa BCV de ese día', str(e.exception))
        self.assertEqual(Abono.objects.count(), 0)

    def test_fecha_no_futura_ni_anterior_a_la_factura(self):
        for mala in [hoy() + timedelta(days=1), self.vieja - timedelta(days=1)]:
            with self.assertRaises(ReglaNegocioError, msg=str(mala)):
                self.abonar(fecha=mala)
        self.assertEqual(self.abonar(fecha=self.vieja).fecha, self.vieja)  # el mismo día de la factura sí
        self.assertEqual(self.abonar(fecha=hoy()).fecha, hoy())

    def test_sin_fecha_en_factura_manual_usa_hoy(self):
        self.assertEqual(self.abonar(fecha=None).fecha, hoy())

    def test_pagado_del_todo_pasa_a_pagado_y_sale_de_por_cobrar(self):
        self.assertEqual(consultas.por_cobrar()['total'], D('100.00'))
        self.abonar(monto=D('100.00'))
        self.f.refresh_from_db()
        self.assertEqual((self.f.estado_pago, self.f.saldo), ('pagado', D('0.00')))
        self.assertEqual(consultas.por_cobrar()['total'], D('0.00'))

    def test_factura_automatica_sigue_con_fecha_de_hoy_y_tasa_vigente(self):
        poner_corte(hoy())
        auto = self.emitida(items=items(('Vestido', 1, '100.00')), descuento_valor=D('0'), envio=D('0'))
        a = servicios.registrar_abono(self.admin, auto, {'moneda': 'VES', 'monto': D('420.00'), 'forma_pago': self.pagomovil,
                                                         'referencia': 'x', 'fecha': hoy() - timedelta(days=9), 'tasa': '99'})
        self.assertEqual((a.fecha, a.tasa_id, a.tasa_valor), (hoy(), self.tasa.pk, D('42.0000')))


class PantallasManualTests(ManualBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def post(self, accion='convertir', **extra):
        datos = {'cliente': self.cliente.pk, 'categoria': self.shein.pk, 'desc': ['Blusa'], 'cant': ['1'], 'precio': ['100'],
                 'descuento_tipo': 'monto', 'descuento_valor': '0', 'envio': '0', 'accion': accion,
                 'codigo_manual': 'S-0815', 'fecha_factura': self.vieja.isoformat(), 'tasa_manual': '41,5'}
        datos.update(extra)
        return self.client.post(reverse('facturas:nueva'), datos)

    def test_el_formulario_muestra_los_campos_manuales_solo_antes_del_corte(self):
        html = self.client.get(reverse('facturas:nueva')).content.decode()
        for nombre in ['name="codigo_manual"', 'name="fecha_factura"', 'name="tasa_manual"', 'Escribe el número tal cual aparece en tu control']:
            self.assertIn(nombre, html)
        self.assertNotIn('Se asignará el número', html)
        poner_corte(hoy())
        html = self.client.get(reverse('facturas:nueva')).content.decode()
        self.assertNotIn('name="codigo_manual"', html)
        self.assertIn('Se asignará el número S01 automáticamente', html)

    def test_convertir_desde_el_formulario_manual(self):
        self.post()
        f = Factura.objects.get(tipo='factura')
        self.assertEqual((f.codigo, f.numeracion, f.fecha_factura, f.tasa_valor, f.total_bs), ('S-0815', 'manual', self.vieja, D('41.5000'), D('4150.00')))
        detalle = self.client.get(reverse('facturas:detalle', args=[f.pk])).content.decode()
        self.assertIn('S-0815', detalle)
        self.assertIn(self.vieja.strftime('%d/%m/%Y'), detalle)

    def test_error_manual_no_guarda_nada_y_conserva_lo_escrito(self):
        r = self.post(codigo_manual='')
        self.assertContains(r, 'número de factura')
        self.assertContains(r, 'value="41,5"')
        self.assertEqual(Factura.objects.count(), 0)
        r = self.post(fecha_factura='no-es-fecha')
        self.assertContains(r, 'fecha')
        self.assertEqual(Factura.objects.count(), 0)

    def test_convertir_desde_el_detalle(self):
        d = self.borrador()
        self.assertContains(self.client.get(reverse('facturas:detalle', args=[d.pk])), 'name="codigo_manual"')
        self.client.post(reverse('facturas:convertir', args=[d.pk]), {'codigo_manual': 'A-77', 'fecha_factura': self.vieja.isoformat(), 'tasa_manual': '40'})
        d.refresh_from_db()
        self.assertEqual((d.codigo, d.numeracion, d.fecha_factura), ('A-77', 'manual', self.vieja))
        self.client.post(reverse('facturas:convertir', args=[self.borrador().pk]), {'codigo_manual': 'A-77', 'fecha_factura': self.vieja.isoformat(), 'tasa_manual': '40'})
        self.assertEqual(Factura.objects.filter(tipo='factura').count(), 1)  # duplicado: no pasa

    def test_tasa_propuesta_al_cambiar_la_fecha(self):
        tasa_de(self.vieja, '40.2500')
        r = self.client.get(reverse('facturas:manual_campos'), {'fecha_factura': self.vieja.isoformat(), 'codigo_manual': 'S-9'})
        self.assertContains(r, 'value="40,2500"')
        self.assertContains(r, 'value="S-9"')
        r = self.client.get(reverse('facturas:manual_campos'), {'fecha_factura': (self.vieja - timedelta(days=90)).isoformat()})
        self.assertContains(r, 'Tasa BCV de ese día')
        self.assertNotContains(r, 'value="40,2500"')

    def test_no_se_editan_codigo_ni_fecha_despues_de_emitida(self):
        f = self.manual()
        self.client.post(reverse('facturas:editar', args=[f.pk]), {
            'cliente': self.cliente.pk, 'categoria': self.shein.pk, 'desc': ['Blusa'], 'cant': ['1'], 'precio': ['10'],
            'descuento_tipo': 'monto', 'descuento_valor': '0', 'envio': '0', 'codigo_manual': 'OTRO', 'fecha_factura': hoy().isoformat(),
            'codigo': 'OTRO', 'numeracion': 'automatica'})
        f.refresh_from_db()
        self.assertEqual((f.codigo, f.numeracion, f.fecha_factura, f.total), ('S-0815', 'manual', self.vieja, D('10.00')))
        self.assertEqual(f.total_bs, D('415.00'))  # con la tasa de su día
        html = self.client.get(reverse('facturas:editar', args=[f.pk])).content.decode()
        self.assertNotIn('name="codigo_manual"', html)
        self.assertNotIn('name="fecha_factura"', html)

    def test_lista_agrupa_por_la_fecha_original(self):
        self.manual(fecha=date(2026, 11, 10))
        auto_hoy = self.borrador()  # un borrador de hoy
        r = self.client.get(reverse('facturas:lista'))
        etiquetas = [g[0] for g in r.context['grupos']]
        self.assertTrue(any('Noviembre' in e for e in etiquetas), etiquetas)
        self.assertEqual(len(etiquetas), 2)
        r = self.client.get(reverse('facturas:lista'), {'mes': '2026-11'})
        self.assertEqual([f.codigo for f in r.context['grupos'][0][1]], ['S-0815'])
        self.assertEqual(r.context['total'], 1)
        self.assertIn(('2026-11', 'Noviembre 2026'), consultas.meses_disponibles())
        self.assertContains(self.client.get(reverse('facturas:lista'), {'q': 's-0815'}), 'S-0815')
        del auto_hoy

    def test_ficha_del_cliente_y_comprobante_usan_la_fecha_original(self):
        f = self.manual(fecha=date(2026, 11, 10))
        ficha = self.client.get(reverse('clientes:ficha', args=[self.cliente.pk])).content.decode()
        self.assertIn('S-0815', ficha)
        self.assertIn('10/11', ficha)
        comp = self.client.get(reverse('facturas:comprobante', args=[f.pk])).content.decode()
        self.assertIn('10/11/2026', comp)
        self.assertIn('S-0815', comp)
        self.assertIn('Factura-S-0815-', comprobante_nombre(f))

    def test_abono_desde_la_pantalla_con_fecha_y_tasa(self):
        f = self.manual(fecha=date(2026, 11, 10), tasa='40', items=items(('Vestido', 1, '100.00')), descuento_valor=D('0'), envio=D('0'))
        url = reverse('facturas:abono', args=[f.pk])
        html = self.client.get(url).content.decode()
        self.assertIn('name="fecha"', html)
        pm = FormaPago.objects.get(nombre='Pago móvil')
        r = self.client.post(url, {'moneda': 'VES', 'monto': '2.000,00', 'forma_pago': pm.pk, 'referencia': 'z', 'fecha': '2026-11-15', 'tasa': '50'})
        self.assertEqual(r.status_code, 302)
        a = Abono.objects.get()
        self.assertEqual((a.fecha, a.tasa_valor, a.monto_usd), (date(2026, 11, 15), D('50.0000'), D('40.00')))
        detalle = self.client.get(reverse('facturas:detalle', args=[f.pk])).content.decode()
        self.assertIn('15/11/2026', detalle)
        r = self.client.post(url, {'moneda': 'VES', 'monto': '1.000,00', 'forma_pago': pm.pk, 'referencia': 'z', 'fecha': '2026-11-05'})
        self.assertContains(r, 'anterior')

    def test_abono_de_factura_automatica_no_muestra_fecha_ni_tasa_editables(self):
        poner_corte(hoy())
        f = self.emitida()
        html = self.client.get(reverse('facturas:abono', args=[f.pk])).content.decode()
        self.assertNotIn('name="fecha"', html)
        self.assertNotIn('name="tasa"', html)

    def test_vista_previa_del_abono_usa_la_tasa_escrita(self):
        f = self.manual(fecha=date(2026, 11, 10), tasa='40', items=items(('Vestido', 1, '100.00')), descuento_valor=D('0'), envio=D('0'))
        r = self.client.post(reverse('facturas:abono_vista', args=[f.pk]), {'moneda': 'VES', 'monto': '1000', 'fecha': '2026-11-15', 'tasa': '50'})
        self.assertContains(r, '20,00')


def comprobante_nombre(f):
    from . import comprobante
    return comprobante.nombre_archivo(f)
