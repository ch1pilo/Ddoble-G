"""HU-06 Abonos: reglas en el backend (moneda, tasa del día, referencia, saldo, anulación) y pantallas."""
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from bitacora.models import Bitacora
from bitacora.servicios import ReglaNegocioError
from catalogos.models import Configuracion, FormaPago
from nucleo.pruebas import grupo_con, usuario
from tasas.models import TasaCambio

from . import consultas, servicios
from .models import Abono, Factura
from .tests import Base, D, items, nueva_tasa


class AbonoBase(Base):
    def setUp(self):
        super().setUp()
        # total 100,00 $ exactos: 1 artículo de 100 sin descuento ni envío
        self.f = self.emitida(items=items(('Vestido', 1, '100.00')), descuento_valor=D('0'), envio=D('0'))
        self.zelle = FormaPago.objects.get(nombre='Zelle')
        self.pagomovil = FormaPago.objects.get(nombre='Pago móvil')
        self.efectivo = FormaPago.objects.get(nombre='Efectivo $')

    def abonar(self, moneda='USD', monto='10.00', forma=None, ref='123', usuario_=None):
        return servicios.registrar_abono(usuario_ or self.admin, self.f, {
            'moneda': moneda, 'monto': D(monto), 'forma_pago': forma or self.zelle, 'referencia': ref})

    def recargar(self):
        self.f.refresh_from_db()
        return self.f


class RegistrarAbonoTests(AbonoBase):
    def test_abono_en_dolares(self):
        a = self.abonar('USD', '40.00')
        f = self.recargar()
        self.assertEqual((a.moneda, a.monto_moneda, a.monto_usd, a.tasa_id, a.tasa_valor), ('USD', D('40.00'), D('40.00'), None, None))
        self.assertEqual((f.pagado, f.saldo, f.estado_pago), (D('40.00'), D('60.00'), 'parcial'))
        self.assertEqual(a.fecha, timezone.localdate())
        self.assertEqual(a.registrado_por, self.admin)

    def test_abono_en_bolivares_usa_la_tasa_del_dia_y_la_guarda(self):
        a = self.abonar('VES', '1050.03', forma=self.pagomovil, ref='0048390')
        self.assertEqual(a.tasa, self.tasa)
        self.assertEqual(a.tasa_valor, D('42.0000'))
        self.assertEqual(a.monto_usd, D('25.00'))  # 1050,03 / 42 = 25,0007 -> 25,00
        self.assertEqual(a.monto_moneda, D('1050.03'))
        self.assertEqual(self.recargar().saldo, D('75.00'))

    def test_la_tasa_del_abono_no_cambia_si_luego_cambia_la_tasa(self):
        a = self.abonar('VES', '420.00', forma=self.pagomovil)
        nueva_tasa('50.0000')
        a.refresh_from_db()
        self.assertEqual((a.tasa_valor, a.monto_usd), (D('42.0000'), D('10.00')))

    def test_bolivares_sin_tasa_da_error_claro(self):
        Configuracion.objects.update_or_create(clave='fuente_tasa', defaults={'valor': 'propia'})  # no hay tasa propia registrada
        with self.assertRaises(ReglaNegocioError) as e:
            self.abonar('VES', '100', forma=self.pagomovil)
        self.assertIn('tasa', str(e.exception).lower())
        self.assertEqual(Abono.objects.count(), 0)
        self.abonar('USD', '10')  # en dólares no hace falta tasa

    def test_pagado_cuando_el_saldo_llega_a_cero(self):
        self.abonar('USD', '100.00')
        f = self.recargar()
        self.assertEqual((f.pagado, f.saldo, f.estado_pago), (D('100.00'), D('0.00'), 'pagado'))
        self.assertFalse(f.con_saldo)

    def test_varios_abonos_suman(self):
        self.abonar('USD', '30.00')
        self.abonar('VES', '1260.00', forma=self.pagomovil)  # 30,00 $
        f = self.recargar()
        self.assertEqual((f.pagado, f.saldo, f.estado_pago), (D('60.00'), D('40.00'), 'parcial'))

    def test_no_se_abona_mas_que_el_saldo(self):
        self.abonar('USD', '90.00')
        with self.assertRaises(ReglaNegocioError) as e:
            self.abonar('USD', '10.01')
        self.assertIn('saldo', str(e.exception).lower())
        self.assertEqual(self.recargar().saldo, D('10.00'))

    def test_bolivares_que_exceden_el_saldo_por_un_centavo_se_ajustan(self):
        self.abonar('USD', '90.00')
        # 420,20 Bs / 42 = 10,0048 -> 10,00 (justo); 424,20 / 42 = 10,10 excede por más de 0,01
        a = self.abonar('VES', '420.50', forma=self.pagomovil)  # 10,0119 -> 10,01 excede por 0,01 -> se ajusta a 10,00
        self.assertEqual(a.monto_usd, D('10.00'))
        self.assertEqual(a.monto_moneda, D('420.50'))
        self.assertEqual(self.recargar().estado_pago, 'pagado')

    def test_bolivares_que_exceden_mas_de_un_centavo_se_rechazan(self):
        self.abonar('USD', '90.00')
        with self.assertRaises(ReglaNegocioError):
            self.abonar('VES', '424.20', forma=self.pagomovil)

    def test_referencia_obligatoria_si_la_forma_la_pide(self):
        with self.assertRaises(ReglaNegocioError) as e:
            self.abonar('USD', '10', forma=self.zelle, ref='  ')
        self.assertIn('referencia', str(e.exception).lower())
        a = self.abonar('USD', '10', forma=self.efectivo, ref='')  # efectivo no la pide
        self.assertEqual(a.referencia, '')

    def test_forma_de_pago_debe_ser_de_la_moneda(self):
        with self.assertRaises(ReglaNegocioError):
            self.abonar('USD', '10', forma=self.pagomovil)  # pago móvil es solo Bs
        with self.assertRaises(ReglaNegocioError):
            self.abonar('VES', '420', forma=self.zelle)  # Zelle es solo $
        ambas = FormaPago.objects.create(nombre='Mixto', moneda='ambas')
        self.assertEqual(self.abonar('USD', '5', forma=ambas).forma_pago, ambas)
        self.assertEqual(self.abonar('VES', '210', forma=ambas).monto_usd, D('5.00'))

    def test_forma_desactivada_se_rechaza(self):
        self.zelle.activo = False
        self.zelle.save()
        with self.assertRaises(ReglaNegocioError):
            self.abonar('USD', '10')

    def test_montos_invalidos(self):
        for monto in ('0', '-5', '0.001'):
            with self.assertRaises(ReglaNegocioError):
                self.abonar('USD', monto)
        with self.assertRaises(ReglaNegocioError):
            self.abonar('EUR', '5')
        with self.assertRaises(ReglaNegocioError):
            self.abonar('VES', '0.01', forma=self.pagomovil)  # equivale a 0,00 $

    def test_solo_facturas_emitidas_no_anuladas_con_saldo(self):
        with self.assertRaises(ReglaNegocioError):
            servicios.registrar_abono(self.admin, self.borrador(), {'moneda': 'USD', 'monto': D('5'), 'forma_pago': self.zelle, 'referencia': '1'})
        self.abonar('USD', '100.00')  # liquida
        with self.assertRaises(ReglaNegocioError):
            self.abonar('USD', '1')  # sin saldo
        otra = self.emitida()
        servicios.anular(self.admin, otra, 'cancelada')
        with self.assertRaises(ReglaNegocioError):
            servicios.registrar_abono(self.admin, otra, {'moneda': 'USD', 'monto': D('5'), 'forma_pago': self.zelle, 'referencia': '1'})

    def test_permiso_en_el_servicio(self):
        sin = usuario('sin', grupo_con('Solo ver', 'facturas.view_factura'))
        with self.assertRaises(PermissionDenied):
            self.abonar(usuario_=sin)

    def test_queda_en_bitacora(self):
        a = self.abonar('VES', '420.00', forma=self.pagomovil, ref='77')
        b = Bitacora.objects.get(tabla='facturas_abono', registro_id=a.pk, accion='crear')
        self.assertEqual((b.usuario, b.despues['monto_usd'], b.despues['referencia'], b.despues['factura_id']), (self.admin, '10.00', '77', self.f.pk))

    def test_check_monto_positivo_en_la_base(self):
        a = self.abonar('USD', '10')
        with self.assertRaises(IntegrityError), transaction.atomic():
            Abono.objects.filter(pk=a.pk).update(monto_moneda=D('0'))


class AnularAbonoTests(AbonoBase):
    def test_anular_recalcula_y_queda_en_bitacora(self):
        a1, a2 = self.abonar('USD', '40'), self.abonar('USD', '60')
        self.assertEqual(self.recargar().estado_pago, 'pagado')
        servicios.anular_abono(self.admin, a2, 'se registró en la factura equivocada')
        f = self.recargar()
        self.assertEqual((f.pagado, f.saldo, f.estado_pago), (D('40.00'), D('60.00'), 'parcial'))
        a2.refresh_from_db()
        self.assertEqual((a2.anulado, a2.motivo_anulacion), (True, 'se registró en la factura equivocada'))
        b = Bitacora.objects.get(tabla='facturas_abono', registro_id=a2.pk, accion='anular')
        self.assertEqual((b.antes['anulado'], b.despues['anulado'], b.motivo), (False, True, 'se registró en la factura equivocada'))
        servicios.anular_abono(self.admin, a1, 'otro error')
        self.assertEqual((self.recargar().pagado, self.f.estado_pago), (D('0.00'), 'pendiente'))

    def test_motivo_obligatorio_y_no_se_anula_dos_veces(self):
        a = self.abonar('USD', '10')
        with self.assertRaises(ReglaNegocioError):
            servicios.anular_abono(self.admin, a, '  ')
        servicios.anular_abono(self.admin, a, 'error')
        with self.assertRaises(ReglaNegocioError):
            servicios.anular_abono(self.admin, a, 'otra vez')

    def test_permiso_anular_abono(self):
        a = self.abonar('USD', '10')
        solo = usuario('registra', grupo_con('Solo registra', 'facturas.view_factura', 'facturas.registrar_abono'))
        with self.assertRaises(PermissionDenied):
            servicios.anular_abono(solo, a, 'x')

    def test_nada_se_borra(self):
        a = self.abonar('USD', '10')
        servicios.anular_abono(self.admin, a, 'x')
        self.assertTrue(Abono.objects.filter(pk=a.pk).exists())

    def test_se_puede_volver_a_abonar_el_saldo_liberado(self):
        a = self.abonar('USD', '100')
        servicios.anular_abono(self.admin, a, 'x')
        self.abonar('USD', '100')
        self.assertEqual(self.recargar().estado_pago, 'pagado')


class FacturaConAbonosTests(AbonoBase):
    def test_no_se_anula_una_factura_con_abonos_vigentes(self):
        a = self.abonar('USD', '10')
        with self.assertRaises(ReglaNegocioError) as e:
            servicios.anular(self.admin, self.f, 'cancelada')
        self.assertIn('abonos', str(e.exception).lower())
        self.assertFalse(self.recargar().anulada)
        servicios.anular_abono(self.admin, a, 'x')
        servicios.anular(self.admin, self.f, 'cancelada')  # ya sin abonos vigentes
        self.assertTrue(self.recargar().anulada)

    def datos_edicion(self, precio):
        return {'items': items(('Vestido', 1, precio)), 'descuento_tipo': 'porcentaje', 'descuento_valor': D('0'), 'envio': D('0')}

    def test_editar_con_total_menor_a_lo_pagado_se_bloquea(self):
        self.abonar('USD', '60')
        with self.assertRaises(ReglaNegocioError) as e:
            servicios.editar(self.admin, self.f, self.datos_edicion('59.99'))
        self.assertIn('pagado', str(e.exception).lower())
        self.assertEqual(self.recargar().total, D('100.00'))

    def test_editar_recalcula_saldo_y_estado(self):
        self.abonar('USD', '60')
        servicios.editar(self.admin, self.f, self.datos_edicion('60.00'))
        f = self.recargar()
        self.assertEqual((f.total, f.pagado, f.saldo, f.estado_pago), (D('60.00'), D('60.00'), D('0.00'), 'pagado'))
        servicios.editar(self.admin, self.f, self.datos_edicion('150.00'))
        f = self.recargar()
        self.assertEqual((f.saldo, f.estado_pago), (D('90.00'), 'parcial'))

    def test_las_anuladas_no_cuentan_en_pagado_y_los_totales_coinciden(self):
        self.abonar('USD', '25')
        anulable = self.abonar('USD', '15')
        servicios.anular_abono(self.admin, anulable, 'x')
        f = self.recargar()
        self.assertEqual(f.pagado, D('25.00'))
        # un solo cálculo: lo guardado coincide con recalcular
        guardado = (f.pagado, f.saldo, f.estado_pago)
        servicios.recalcular_pago(f, guardar=False)
        self.assertEqual((f.pagado, f.saldo, f.estado_pago), guardado)
        self.assertEqual(consultas.por_cobrar()['total'], D('75.00'))


class PantallaAbonoTests(AbonoBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        self.url = reverse('facturas:abono', args=[self.f.pk])

    def post(self, **extra):
        datos = {'moneda': 'USD', 'monto': '40,00', 'forma_pago': self.zelle.pk, 'referencia': '9981'}
        datos.update(extra)
        return self.client.post(self.url, datos)

    def test_get_muestra_saldo_y_formas(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '100,00 $')
        self.assertContains(r, 'Zelle')
        self.assertNotContains(r, 'Pago móvil')  # por defecto en $: solo formas compatibles

    def test_post_registra_y_redirige_al_detalle(self):
        r = self.post()
        self.assertRedirects(r, reverse('facturas:detalle', args=[self.f.pk]))
        self.assertEqual(self.recargar().pagado, D('40.00'))

    def test_error_se_muestra_sin_guardar(self):
        r = self.post(referencia='')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'referencia')
        self.assertEqual(Abono.objects.count(), 0)

    def test_vista_previa_calcula_saldo_despues_en_el_servidor(self):
        r = self.client.post(reverse('facturas:abono_vista', args=[self.f.pk]),
                             {'moneda': 'VES', 'monto': '1.050,03', 'forma_pago': self.pagomovil.pk})
        self.assertContains(r, '25,00 $')
        self.assertContains(r, '75,00 $')  # saldo después
        self.assertContains(r, '42,0000')

    def test_campos_cambian_las_formas_segun_la_moneda(self):
        r = self.client.post(reverse('facturas:abono_campos', args=[self.f.pk]), {'moneda': 'VES', 'monto': '10'})
        self.assertContains(r, 'Pago móvil')
        self.assertNotContains(r, 'Zelle')

    def test_detalle_muestra_abonos_y_anulado_tachado(self):
        self.abonar('VES', '420.00', forma=self.pagomovil, ref='4455')
        a2 = self.abonar('USD', '5')
        servicios.anular_abono(self.admin, a2, 'error de dedo')
        r = self.client.get(reverse('facturas:detalle', args=[self.f.pk]))
        self.assertContains(r, 'Pago móvil')
        self.assertContains(r, '4455')
        self.assertContains(r, 'Bs 420,00')
        self.assertContains(r, 'error de dedo')
        self.assertContains(r, 'a la tasa de hoy')
        self.assertContains(r, 'abono-anulado')

    def test_anular_desde_la_pantalla(self):
        a = self.abonar('USD', '10')
        r = self.client.post(reverse('facturas:abono_anular', args=[self.f.pk, a.pk]), {'motivo': ''})
        a.refresh_from_db()
        self.assertFalse(a.anulado)
        self.client.post(reverse('facturas:abono_anular', args=[self.f.pk, a.pk]), {'motivo': 'equivocado'})
        a.refresh_from_db()
        self.assertTrue(a.anulado)

    def test_permisos_403(self):
        a = self.abonar('USD', '10')
        sin = usuario('lectora', grupo_con('Lectora', 'facturas.view_factura'))
        self.client.force_login(sin)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.post().status_code, 403)
        self.assertEqual(self.client.post(reverse('facturas:abono_vista', args=[self.f.pk]), {}).status_code, 403)
        self.assertEqual(self.client.post(reverse('facturas:abono_campos', args=[self.f.pk]), {}).status_code, 403)
        self.assertEqual(self.client.post(reverse('facturas:abono_anular', args=[self.f.pk, a.pk]), {'motivo': 'x'}).status_code, 403)
        detalle = self.client.get(reverse('facturas:detalle', args=[self.f.pk]))
        self.assertNotContains(detalle, self.url)

    def test_abono_a_borrador_o_anulada_redirige(self):
        b = self.borrador()
        r = self.client.get(reverse('facturas:abono', args=[b.pk]))
        self.assertRedirects(r, reverse('facturas:detalle', args=[b.pk]))

    def test_saldo_consistente_en_lista_detalle_ficha_y_por_cobrar(self):
        self.abonar('USD', '30')
        lista = self.client.get(reverse('facturas:lista'))
        self.assertContains(lista, '70,00 $')
        detalle = self.client.get(reverse('facturas:detalle', args=[self.f.pk]))
        self.assertContains(detalle, '70,00 $')
        ficha = self.client.get(reverse('clientes:ficha', args=[self.cliente.pk]))
        self.assertContains(ficha, '70,00 $')
        self.assertEqual(consultas.por_cobrar()['total'], D('70.00'))
