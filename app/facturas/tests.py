from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from bitacora.models import Bitacora
from bitacora.servicios import ReglaNegocioError
from catalogos.forms import TiendaForm
from catalogos.models import Categoria, Configuracion, ContadorFactura, EscalaDescuento, EstadoPedido, FormaPago, PrefijoTelefono, Zona
from clientes.models import Cliente
from nucleo.pruebas import grupo_con, usuario
from tasas.models import TasaCambio
from tasas.servicios import SinTasaError

from . import consultas, forms, servicios
from .models import Factura, ItemFactura

D = Decimal


def nueva_tasa(valor='42.0000', fuente='bcv_usd'):
    return TasaCambio.objects.create(fuente=fuente, valor=D(valor), fecha=timezone.localdate(), consultada=timezone.now())


def nuevo_cliente(nombre='Andrea', apellido='Camargo', numero='5512830'):
    return Cliente.objects.create(nombre=nombre, apellido=apellido, numero=numero, zona=Zona.objects.get(nombre='Maracaibo'),
                                  prefijo_telefono=PrefijoTelefono.objects.get(pais__codigo='+58', codigo='412'))


def items(*lineas):
    return [{'descripcion': d, 'cantidad': c, 'precio_unitario': D(p)} for d, c, p in lineas]


class Base(TestCase):
    def setUp(self):
        self.admin = usuario('georgina', 'Administrador')
        self.shein = Categoria.objects.get(prefijo='S')
        self.temu = Categoria.objects.get(prefijo='T')
        self.cliente = nuevo_cliente()
        self.tasa = nueva_tasa()
        Configuracion.objects.update_or_create(clave="numeracion_automatica_desde", defaults={"valor": "2000-01-01"})  # numeración automática (como siempre)

    def datos(self, **extra):
        d = {'cliente': self.cliente, 'categoria': self.shein, 'items': items(('Blusa', 2, '38.00'), ('Zapatillas', 1, '112.50')),
             'descuento_tipo': 'porcentaje', 'descuento_valor': D('10'), 'envio': D('24.00')}
        d.update(extra)
        return d

    def borrador(self, **extra):
        return servicios.crear_borrador(self.admin, self.datos(**extra))

    def emitida(self, **extra):
        return servicios.convertir(self.admin, self.borrador(**extra))


class TotalesTests(Base):
    def test_totales_con_porcentaje_y_envio(self):
        f = self.borrador()
        # 76,00 + 112,50 = 188,50; 10 % = 18,85; + 24,00 = 193,65 (los números de la maqueta)
        self.assertEqual((f.subtotal, f.descuento_monto, f.envio, f.total), (D('188.50'), D('18.85'), D('24.00'), D('193.65')))
        self.assertEqual(f.saldo, D('193.65'))
        self.assertEqual(f.estado_pago, 'pendiente')

    def test_descuento_en_monto(self):
        f = self.borrador(descuento_tipo='monto', descuento_valor=D('8'), envio=D('0'))
        self.assertEqual((f.descuento_monto, f.total), (D('8.00'), D('180.50')))

    def test_redondeo_half_up_con_decimal(self):
        f = self.borrador(items=items(('A', 3, '10.01')), descuento_valor=D('10'), envio=D('0'))
        self.assertEqual(f.subtotal, D('30.03'))
        self.assertEqual(f.descuento_monto, D('3.00'))  # 3,003 -> 3,00
        f2 = self.borrador(items=items(('A', 1, '0.05')), descuento_valor=D('10'), envio=D('0'))
        self.assertEqual(f2.descuento_monto, D('0.01'))  # 0,005 -> 0,01 (mitad hacia arriba)
        self.assertIsInstance(f.total, Decimal)

    def test_reglas_de_validacion(self):
        malos = [dict(items=[]), dict(items=items(('A', 0, '5'))), dict(items=items(('A', 1, '-5'))), dict(items=items((' ', 1, '5'))),
                 dict(descuento_valor=D('101')), dict(descuento_tipo='monto', descuento_valor=D('999')), dict(envio=D('-1')),
                 dict(descuento_valor=D('-1')), dict(descuento_tipo='raro')]
        for extra in malos:
            with self.assertRaises(ReglaNegocioError, msg=extra):
                self.borrador(**extra)
        self.assertEqual(Factura.objects.count(), 0)

    def test_cliente_y_tienda_obligatorios_y_activos(self):
        with self.assertRaises(ReglaNegocioError):
            self.borrador(cliente=None)
        with self.assertRaises(ReglaNegocioError):
            self.borrador(categoria=None)
        self.cliente.activo = False
        self.cliente.save()
        with self.assertRaises(ReglaNegocioError):
            self.borrador()
        self.cliente.activo = True
        self.cliente.save()
        self.shein.activo = False
        self.shein.save()
        with self.assertRaises(ReglaNegocioError):
            self.borrador()

    def test_decimal_es(self):
        self.assertEqual(forms.decimal_es('1.234,50'), D('1234.50'))
        self.assertEqual(forms.decimal_es('38,5'), D('38.5'))
        self.assertEqual(forms.decimal_es('38.5'), D('38.5'))
        self.assertIsNone(forms.decimal_es(' '))
        with self.assertRaises(ReglaNegocioError):
            forms.decimal_es('abc')


class RestriccionesBDTests(Base):
    """Las reglas también viven en la base de datos (CHECK y UNIQUE)."""

    def test_check_y_unique(self):
        f = self.emitida()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Factura.objects.create(cliente=self.cliente, categoria=self.shein, tipo='factura', creada_por=self.admin)  # sin número
        with self.assertRaises(IntegrityError), transaction.atomic():
            Factura.objects.create(cliente=self.cliente, categoria=self.shein, tipo='factura', numero=f.numero, anio=f.anio, creada_por=self.admin)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Factura.objects.create(cliente=self.cliente, categoria=self.shein, total=D('-1'), creada_por=self.admin)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ItemFactura.objects.create(factura=f, descripcion='x', cantidad=0, precio_unitario=D('1'), subtotal=D('0'))
        with self.assertRaises(IntegrityError), transaction.atomic():
            ItemFactura.objects.create(factura=f, descripcion='x', cantidad=1, precio_unitario=D('-1'), subtotal=D('0'))


class ConversionTests(Base):
    def test_borrador_no_tiene_numero_ni_tasa(self):
        f = self.borrador()
        self.assertTrue(f.es_borrador)
        self.assertEqual((f.numero, f.codigo, f.tasa_valor, f.total_bs, f.estado_pedido), (None, '', None, None, None))

    def test_numeros_consecutivos_por_tienda_y_codigo(self):
        a, b = self.emitida(), self.emitida()
        t = self.emitida(categoria=self.temu)
        self.assertEqual((a.numero, a.codigo, b.numero, b.codigo, t.codigo), (1, 'S01', 2, 'S02', 'T01'))
        self.assertEqual(ContadorFactura.objects.get(categoria=self.shein, anio=timezone.localdate().year).ultimo_numero, 2)

    def test_codigo_con_dos_digitos_minimo_y_pasa_de_99(self):
        ContadorFactura.objects.update_or_create(categoria=self.shein, anio=timezone.localdate().year, defaults={'ultimo_numero': 8})
        self.assertEqual(self.emitida().codigo, 'S09')
        ContadorFactura.objects.update_or_create(categoria=self.shein, anio=timezone.localdate().year, defaults={'ultimo_numero': 98})
        self.assertEqual(self.emitida().codigo, 'S99')
        self.assertEqual(self.emitida().codigo, 'S100')

    def test_el_numero_de_una_anulada_no_se_reutiliza(self):
        a = self.emitida()
        servicios.anular(self.admin, a, 'error')
        b = self.emitida()
        self.assertEqual((a.codigo, b.codigo), ('S01', 'S02'))

    def test_el_numero_de_un_borrador_descartado_no_gasta_numero(self):
        d = self.borrador()
        servicios.anular(self.admin, d, 'no va')
        self.assertEqual(self.emitida().codigo, 'S01')

    def test_foto_de_la_tasa_y_total_bs(self):
        f = self.emitida()
        self.assertEqual((f.tasa_id, f.tasa_valor, f.total_bs), (self.tasa.pk, D('42.0000'), D('8133.30')))  # 193,65 x 42
        nueva_tasa('50.0000')
        f.refresh_from_db()
        self.assertEqual(f.total_bs, D('8133.30'))
        self.assertEqual(consultas.bs_de(f, consultas.tasa_hoy()), D('8133.30'))

    def test_primer_estado_activo_por_orden(self):
        primero = EstadoPedido.objects.order_by('orden').first()
        self.assertEqual(self.emitida().estado_pedido, primero)
        primero.activo = False
        primero.save()
        self.assertEqual(self.emitida().estado_pedido, EstadoPedido.objects.filter(activo=True).order_by('orden').first())

    def test_sin_tasa_no_convierte(self):
        TasaCambio.objects.all().delete()
        d = self.borrador()
        with self.assertRaises(SinTasaError):
            servicios.convertir(self.admin, d)
        d.refresh_from_db()
        self.assertTrue(d.es_borrador)
        self.assertFalse(ContadorFactura.objects.filter(categoria=self.shein).exists())

    def test_no_se_convierte_dos_veces_ni_un_descartado(self):
        f = self.emitida()
        with self.assertRaises(ReglaNegocioError):
            servicios.convertir(self.admin, f)
        d = self.borrador()
        servicios.anular(self.admin, d, 'no')
        with self.assertRaises(ReglaNegocioError):
            servicios.convertir(self.admin, d)

    def test_numero_de_compra_solo_cuenta_emitidas_no_anuladas(self):
        self.assertEqual(self.emitida().numero_compra, 1)
        self.borrador()  # un borrador no cuenta
        b = self.emitida()
        self.assertEqual(b.numero_compra, 2)
        servicios.anular(self.admin, b, 'x')
        self.assertEqual(self.emitida().numero_compra, 2)  # la anulada no cuenta
        self.assertIsNone(self.emitida(categoria=self.temu).numero_compra)  # Temu no cuenta compras

    def test_conversion_y_bitacora(self):
        f = self.emitida()
        b = Bitacora.objects.get(tabla='facturas_factura', registro_id=f.pk, accion='emitir')
        self.assertEqual((b.antes['tipo'], b.despues['tipo'], b.despues['codigo']), ('borrador', 'factura', 'S01'))

    def test_dos_conversiones_seguidas_desde_instancias_viejas_dan_numeros_distintos(self):
        a, b = self.borrador(), self.borrador()
        a2, b2 = Factura.objects.get(pk=a.pk), Factura.objects.get(pk=b.pk)
        servicios.convertir(self.admin, a2)
        servicios.convertir(self.admin, b2)
        self.assertEqual(sorted(Factura.objects.filter(tipo='factura').values_list('numero', flat=True)), [1, 2])


class AvisoDescuentoTests(Base):
    def setUp(self):
        super().setUp()
        for desde, pct in [(3, 5), (4, 10)]:
            EscalaDescuento.objects.create(categoria=self.shein, desde_compra=desde, porcentaje=D(pct))

    def test_aviso_usa_n_mas_uno(self):
        self.assertIsNone(servicios.aviso_descuento(self.cliente, self.shein)['porcentaje'])  # 0 compras: la 1.ª no tiene escala
        self.emitida()
        self.emitida()
        a = servicios.aviso_descuento(self.cliente, self.shein)
        self.assertEqual((a['compras'], a['porcentaje']), (2, D('5.00')))  # la 3.ª compra = 5 %
        self.assertIn('lleva 2 compras en Shein', a['texto'])
        self.assertIn('le corresponde 5 % de descuento', a['texto'])
        self.emitida()
        self.assertEqual(servicios.aviso_descuento(self.cliente, self.shein)['porcentaje'], D('10.00'))

    def test_borradores_y_anuladas_no_cuentan_y_escala_inactiva_no_aplica(self):
        self.emitida()
        self.borrador()
        x = self.emitida()
        servicios.anular(self.admin, x, 'x')
        self.assertEqual(servicios.aviso_descuento(self.cliente, self.shein)['compras'], 1)
        EscalaDescuento.objects.filter(desde_compra=3).update(activo=False)
        self.emitida()
        self.assertIsNone(servicios.aviso_descuento(self.cliente, self.shein)['porcentaje'])  # la 3.ª ya no tiene escala activa

    def test_tienda_que_no_cuenta_compras_no_avisa_y_es_solo_aviso(self):
        self.assertIsNone(servicios.aviso_descuento(self.cliente, self.temu))
        f = self.borrador(descuento_valor=D('0'))
        self.assertEqual(f.descuento_monto, D('0.00'))  # el aviso no aplica descuento solo


class EdicionTests(Base):
    def test_borrador_se_edita_libre(self):
        d = self.borrador()
        otro = nuevo_cliente('Luisa', 'Paz', '3380172')
        servicios.editar(self.admin, d, self.datos(cliente=otro, categoria=self.temu, items=items(('Bolso', 1, '41'))))
        d.refresh_from_db()
        self.assertEqual((d.cliente, d.categoria, d.total), (otro, self.temu, D('60.90')))  # 41 - 10 % + 24
        self.assertEqual(d.items.count(), 1)

    def test_emitida_edita_articulos_descuento_y_envio_con_tasa_guardada(self):
        f = self.emitida()
        nueva_tasa('99.0000')
        servicios.editar(self.admin, f, self.datos(items=items(('Vestido', 1, '100')), descuento_valor=D('0'), envio=D('10')))
        f.refresh_from_db()
        self.assertEqual((f.total, f.total_bs, f.saldo, f.codigo, f.numero), (D('110.00'), D('4620.00'), D('110.00'), 'S01', 1))
        b = Bitacora.objects.get(tabla='facturas_factura', registro_id=f.pk, accion='editar')
        self.assertEqual((b.antes['total'], b.despues['total']), ('193.65', '110.00'))
        self.assertEqual(b.antes['items'][0]['descripcion'], 'Blusa')
        self.assertEqual(b.despues['items'][0]['descripcion'], 'Vestido')

    def test_emitida_no_cambia_cliente_ni_tienda(self):
        f = self.emitida()
        with self.assertRaises(ReglaNegocioError):
            servicios.editar(self.admin, f, self.datos(cliente=nuevo_cliente('Otra', 'Cliente', '1111111')))
        with self.assertRaises(ReglaNegocioError):
            servicios.editar(self.admin, f, self.datos(categoria=self.temu))
        f.refresh_from_db()
        self.assertEqual((f.cliente, f.categoria), (self.cliente, self.shein))

    def test_anulada_no_se_edita(self):
        f = self.emitida()
        servicios.anular(self.admin, f, 'x')
        with self.assertRaises(ReglaNegocioError):
            servicios.editar(self.admin, f, self.datos())


class AnulacionTests(Base):
    def test_motivo_obligatorio_y_queda_en_bitacora(self):
        f = self.emitida()
        for malo in ['', '  ', None]:
            with self.assertRaises(ReglaNegocioError):
                servicios.anular(self.admin, f, malo)
        servicios.anular(self.admin, f, 'La clienta canceló')
        f.refresh_from_db()
        self.assertTrue(f.anulada)
        self.assertEqual(f.motivo_anulacion, 'La clienta canceló')
        self.assertEqual(Bitacora.objects.get(accion='anular', registro_id=f.pk).motivo, 'La clienta canceló')
        with self.assertRaises(ReglaNegocioError):
            servicios.anular(self.admin, f, 'otra vez')

    def test_no_suma_en_por_cobrar_ni_cuenta_como_compra(self):
        f = self.emitida()
        self.assertEqual(consultas.por_cobrar()['total'], D('193.65'))
        servicios.anular(self.admin, f, 'x')
        self.assertEqual(consultas.por_cobrar()['total'], D('0.00'))
        self.assertEqual(servicios.compras_del_cliente(self.cliente, self.shein), 0)

    def test_permisos_de_anulacion(self):
        crea = usuario('crea', grupo_con('Crea', 'facturas.add_factura', 'facturas.view_factura'))
        f = self.emitida()
        with self.assertRaises(PermissionDenied):
            servicios.anular(crea, f, 'x')  # una factura emitida exige anular_factura
        d = servicios.crear_borrador(crea, self.datos())
        servicios.anular(crea, d, 'lo descarto')  # un borrador lo descarta quien lo crea
        self.assertTrue(Factura.objects.get(pk=d.pk).anulada)

    def test_servicios_exigen_permiso(self):
        nadie = usuario('nadie', grupo_con('Vacio'))
        with self.assertRaises(PermissionDenied):
            servicios.crear_borrador(nadie, self.datos())
        d = self.borrador()
        with self.assertRaises(PermissionDenied):
            servicios.convertir(nadie, d)
        with self.assertRaises(PermissionDenied):
            servicios.editar(nadie, d, self.datos())


class TiendasTests(Base):
    def test_prefijo_bloqueado_con_facturas_emitidas(self):
        self.emitida()
        form = TiendaForm({'nombre': 'Shein', 'prefijo': 'Z', 'cuenta_compras': 'on'}, instance=self.shein)
        self.assertTrue(form.fields['prefijo'].disabled)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.shein.refresh_from_db()
        self.assertEqual(self.shein.prefijo, 'S')
        self.shein.prefijo = 'Z'
        with self.assertRaises(ValidationError):
            self.shein.save()

    def test_prefijo_editable_sin_facturas_emitidas_pero_un_borrador_no_lo_bloquea(self):
        self.borrador()
        form = TiendaForm({'nombre': 'Shein', 'prefijo': 'Q', 'cuenta_compras': 'on'}, instance=self.shein)
        self.assertFalse(form.fields['prefijo'].disabled)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.shein.refresh_from_db()
        self.assertEqual(self.shein.prefijo, 'Q')

    def test_el_contador_no_se_edita_y_prefijo_valido(self):
        self.assertNotIn('ultimo_numero', TiendaForm().fields)
        for malo in ['', '1', 'ABCD', 'S', 'A-']:
            f = TiendaForm({'nombre': 'Nueva', 'prefijo': malo})
            self.assertFalse(f.is_valid(), malo)  # vacío, no-letra, largo o repetido (S ya existe)

    def test_pantalla_tiendas_crea_y_desactiva_con_motivo(self):
        self.client.force_login(self.admin)
        r = self.client.post('/ajustes/tiendas/nuevo/', {'nombre': 'Zara', 'prefijo': 'z'})
        self.assertEqual(r.status_code, 302)
        z = Categoria.objects.get(nombre='Zara')
        self.assertEqual((z.prefijo, z.ultimo_del_anio(timezone.localdate().year)), ('Z', 0))
        self.client.post(f'/ajustes/tiendas/{z.pk}/desactivar/', {'motivo': ' '})
        z.refresh_from_db()
        self.assertTrue(z.activo)
        self.client.post(f'/ajustes/tiendas/{z.pk}/desactivar/', {'motivo': 'ya no trae pedidos'})
        z.refresh_from_db()
        self.assertEqual((z.activo, z.motivo_desactivacion), (False, 'ya no trae pedidos'))
        self.assertContains(self.client.get('/ajustes/tiendas/'), 'Tiendas')

    def test_formas_de_pago_iniciales(self):
        datos = {f.nombre: (f.moneda, f.pide_referencia) for f in FormaPago.objects.all()}
        for nombre, esperado in {'Pago móvil': ('ves', True), 'Transferencia': ('ves', True), 'Zelle': ('usd', True),
                                 'Binance': ('usd', True), 'Efectivo $': ('usd', False)}.items():
            self.assertEqual(datos[nombre], esperado, nombre)
        self.assertEqual(FormaPago.objects.filter(nombre='Zelle').count(), 1)

    def test_forma_de_pago_se_crea_con_moneda_y_referencia(self):
        self.client.force_login(self.admin)
        r = self.client.post('/ajustes/formas-pago/nuevo/', {'nombre': 'Euros', 'moneda': 'ambas', 'pide_referencia': 'on'})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(FormaPago.objects.get(nombre='Euros').pide_referencia)


class PantallasTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def post_factura(self, accion='guardar', **extra):
        datos = {'cliente': self.cliente.pk, 'categoria': self.shein.pk, 'desc': ['Blusa', 'Zapatillas'], 'cant': ['2', '1'],
                 'precio': ['38,00', '112,50'], 'descuento_tipo': 'porcentaje', 'descuento_valor': '10', 'envio': '24,00', 'accion': accion}
        datos.update(extra)
        return self.client.post(reverse('facturas:nueva'), datos)

    def test_crear_borrador_y_convertir_desde_el_formulario(self):
        r = self.post_factura()
        f = Factura.objects.get()
        self.assertRedirects(r, reverse('facturas:detalle', args=[f.pk]))
        self.assertEqual((f.tipo, f.total, f.items.count()), ('borrador', D('193.65'), 2))
        self.post_factura(accion='convertir')
        g = Factura.objects.get(tipo='factura')
        self.assertEqual((g.codigo, g.total_bs), ('S01', D('8133.30')))
        detalle = self.client.get(reverse('facturas:detalle', args=[g.pk]))
        self.assertContains(detalle, 'S01')
        self.assertContains(detalle, '193,65 $')
        self.assertContains(detalle, 'Bs 8.133,30')

    def test_el_numero_no_aparece_ni_se_acepta_en_el_formulario(self):
        html = self.client.get(reverse('facturas:nueva')).content.decode()
        for nombre in ['name="numero"', 'name="codigo"', 'name="numero_compra"']:
            self.assertNotIn(nombre, html)
        self.post_factura(accion='convertir', numero='999', codigo='S999')
        g = Factura.objects.get(tipo='factura')
        self.assertEqual((g.numero, g.codigo), (1, 'S01'))
        self.client.post(reverse('facturas:editar', args=[g.pk]), {
            'cliente': self.cliente.pk, 'categoria': self.shein.pk, 'desc': ['Blusa'], 'cant': ['1'], 'precio': ['10'],
            'descuento_tipo': 'monto', 'descuento_valor': '0', 'envio': '0', 'numero': '5', 'codigo': 'X5'})
        g.refresh_from_db()
        self.assertEqual((g.numero, g.codigo, g.total), (1, 'S01', D('10.00')))
        self.assertNotIn('name="numero"', self.client.get(reverse('facturas:editar', args=[g.pk])).content.decode())

    def test_errores_se_muestran_y_no_se_guarda_nada(self):
        r = self.post_factura(cant=['0', '1'])
        self.assertContains(r, 'la cantidad debe ser un número entero')
        r = self.post_factura(precio=['abc', '1'])
        self.assertContains(r, 'no es un número válido')
        r = self.post_factura(cliente='')
        self.assertContains(r, 'Elija el cliente')
        self.assertEqual(Factura.objects.count(), 0)

    def test_convertir_desde_el_detalle_y_sin_tasa(self):
        d = self.borrador()
        TasaCambio.objects.all().delete()
        self.client.post(reverse('facturas:convertir', args=[d.pk]))
        d.refresh_from_db()
        self.assertTrue(d.es_borrador)
        nueva_tasa()
        self.client.post(reverse('facturas:convertir', args=[d.pk]))
        d.refresh_from_db()
        self.assertEqual(d.codigo, 'S01')

    def test_anular_desde_el_detalle_exige_motivo(self):
        f = self.emitida()
        self.client.post(reverse('facturas:anular', args=[f.pk]), {'motivo': ''})
        f.refresh_from_db()
        self.assertFalse(f.anulada)
        self.client.post(reverse('facturas:anular', args=[f.pk]), {'motivo': 'error de captura'})
        f.refresh_from_db()
        self.assertTrue(f.anulada)
        self.assertContains(self.client.get(reverse('facturas:detalle', args=[f.pk])), 'error de captura')

    def test_permisos_en_las_pantallas(self):
        solo_ver = usuario('ver', grupo_con('Ver', 'facturas.view_factura', 'clientes.view_cliente'))
        f = self.emitida()
        self.client.force_login(solo_ver)
        self.assertEqual(self.client.get(reverse('facturas:lista')).status_code, 200)
        self.assertEqual(self.client.get(reverse('facturas:nueva')).status_code, 403)
        self.assertEqual(self.client.get(reverse('facturas:editar', args=[f.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('facturas:convertir', args=[f.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('facturas:anular', args=[f.pk]), {'motivo': 'x'}).status_code, 403)
        self.assertEqual(self.client.post(reverse('facturas:recalcular')).status_code, 403)
        detalle = self.client.get(reverse('facturas:detalle', args=[f.pk])).content.decode()
        for oculto in ['Anular factura', 'Registrar abono', 'Comprobante', 'Editar']:
            self.assertNotIn(oculto, detalle, oculto)
        sin = usuario('sin', grupo_con('Nada', 'clientes.view_cliente'))
        self.client.force_login(sin)
        self.assertEqual(self.client.get(reverse('facturas:lista')).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('facturas:lista')).status_code, 302)

    def test_botones_de_abono_y_comprobante_segun_permiso(self):
        f = self.emitida()
        html = self.client.get(reverse('facturas:detalle', args=[f.pk])).content.decode()
        self.assertIn(reverse('facturas:abono', args=[f.pk]), html)
        self.assertIn(reverse('facturas:comprobante', args=[f.pk]), html)

    def test_endpoints_htmx(self):
        base = {'cliente': self.cliente.pk, 'categoria': self.shein.pk, 'desc': ['A'], 'cant': ['2'], 'precio': ['10,50'],
                'descuento_tipo': 'porcentaje', 'descuento_valor': '10', 'envio': '5'}
        r = self.client.post(reverse('facturas:recalcular'), base)
        self.assertContains(r, '23,90 $')  # 21 - 2,10 + 5
        self.assertContains(r, 'Bs 1.003,80')
        self.assertContains(r, 'hx-swap-oob')
        self.assertContains(r, 'lleva 0 compras en Shein')
        r = self.client.post(reverse('facturas:agregar_linea'), base)
        self.assertContains(r, 'Artículo 2')
        dos = {**base, 'desc': ['A', 'B'], 'cant': ['1', '1'], 'precio': ['1', '2']}
        r = self.client.post(reverse('facturas:quitar_linea', args=[0]), dos)
        self.assertNotContains(r, 'Artículo 2')
        self.assertContains(r, 'value="B"')
        r = self.client.get(reverse('facturas:buscar_cliente'), {'q_cliente': 'camar'})
        self.assertContains(r, 'Andrea Camargo')
        r = self.client.get(reverse('facturas:buscar_cliente'), {'q_cliente': '5512830'})
        self.assertContains(r, 'Andrea Camargo')
        r = self.client.post(reverse('facturas:elegir_cliente'), {**base, 'cliente': self.cliente.pk})
        self.assertContains(r, 'name="cliente" value="%d"' % self.cliente.pk)
        r = self.client.post(reverse('facturas:elegir_cliente'), {**base, 'cliente': ''})
        self.assertContains(r, 'Busque y elija un cliente')

    def test_nueva_factura_con_cliente_elegido_desde_la_ficha(self):
        r = self.client.get(reverse('facturas:nueva') + f'?cliente={self.cliente.pk}')
        self.assertContains(r, 'Andrea Camargo')
        self.assertContains(r, 'lleva 0 compras en Shein')
        self.assertContains(r, 'Se asignará el número S01')


class ListasYTotalesTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        sin_extras = dict(descuento_valor=D('0'), envio=D('0'))
        self.f1 = self.emitida()                                                                       # S01 193,65
        self.f2 = self.emitida(categoria=self.temu, items=items(('Taza', 1, '94')), **sin_extras)       # T01 94,00
        self.luisa = nuevo_cliente('Luisa', 'Paz', '3380172')
        self.f3 = self.emitida(cliente=self.luisa, items=items(('Vestido', 1, '50')), **sin_extras)      # S02 50,00
        self.d = self.borrador(cliente=self.luisa)                                                      # borrador
        self.anulada = self.emitida(items=items(('X', 1, '10')), **sin_extras)                           # S03 anulada
        servicios.anular(self.admin, self.anulada, 'error')

    def test_por_cobrar_suma_saldos_de_emitidas_no_anuladas(self):
        pc = consultas.por_cobrar()
        self.assertEqual((pc['total'], pc['n'], pc['bs']), (D('337.65'), 3, D('14181.30')))
        html = self.client.get(reverse('facturas:lista')).content.decode()
        self.assertIn('337,65 $', html)
        self.assertIn('Bs 14.181,30', html)
        self.assertIn('3 factura', html)

    def test_mismo_numero_en_lista_detalle_ficha_y_por_cobrar(self):
        lista = self.client.get(reverse('facturas:lista')).content.decode()
        detalle = self.client.get(reverse('facturas:detalle', args=[self.f1.pk])).content.decode()
        ficha = self.client.get(reverse('clientes:ficha', args=[self.cliente.pk])).content.decode()
        clientes = self.client.get(reverse('clientes:lista')).content.decode()
        for texto in ['193,65 $', 'Bs 8.133,30']:
            for nombre, html in [('lista', lista), ('detalle', detalle), ('ficha', ficha)]:
                self.assertIn(texto, html, f'{texto} en {nombre}')
        self.assertIn('287,65 $', ficha)  # Andrea debe 193,65 + 94,00 (la anulada no cuenta)
        self.assertIn('287,65 $', clientes)
        self.assertIn('50,00 $', clientes)
        self.assertEqual(consultas.resumen_cliente(self.cliente)['debe']['total'], D('287.65'))

    def test_filtros_de_la_lista(self):
        def codigos(**params):
            r = self.client.get(reverse('facturas:lista'), params)
            return sorted(f.codigo or 'B' for _, fs in r.context['grupos'] for f in fs)
        self.assertEqual(codigos(), ['B', 'S01', 'S02', 'S03', 'T01'])  # la anulada sí se lista (marcada)
        self.assertEqual(codigos(tienda=self.temu.pk), ['T01'])
        self.assertEqual(codigos(tienda='borradores'), ['B'])
        self.assertEqual(codigos(q='paz'), ['B', 'S02'])
        self.assertEqual(codigos(q='T01'), ['T01'])
        self.assertEqual(codigos(q='3380172'), ['B', 'S02'])
        e2 = EstadoPedido.objects.order_by('orden')[1]
        Factura.objects.filter(pk=self.f2.pk).update(estado_pedido=e2)
        self.assertEqual(codigos(pedido=e2.pk), ['T01'])
        Factura.objects.filter(pk=self.f2.pk).update(estado_pago='pagado', pagado=D('94'), saldo=D('0'))
        self.assertEqual(codigos(pago='pagado'), ['T01'])
        self.assertEqual(consultas.por_cobrar()['n'], 2)

    def test_agrupada_por_mes_con_contador(self):
        r = self.client.get(reverse('facturas:lista'))
        grupos = r.context['grupos']
        self.assertEqual(len(grupos), 1)
        self.assertEqual(len(grupos[0][1]), 5)
        self.assertContains(r, '5 facturas')

    def test_ficha_lista_todas_sus_facturas_y_filtra(self):
        r = self.client.get(reverse('clientes:ficha', args=[self.cliente.pk]))
        self.assertEqual(sorted(f.codigo for f in r.context['facturas']), ['S01', 'S03', 'T01'])
        self.assertEqual(r.context['resumen']['compras'], 2)
        self.assertEqual(dict((t.nombre, n) for t, n in r.context['resumen']['por_tienda'])['Shein'], 1)
        r = self.client.get(reverse('clientes:ficha', args=[self.cliente.pk]), {'tienda': self.temu.pk})
        self.assertEqual([f.codigo for f in r.context['facturas']], ['T01'])
        self.assertContains(r, 'Nueva factura para Andrea')

    def test_la_barra_central_nueva_lleva_a_nueva_factura(self):
        html = self.client.get(reverse('facturas:lista')).content.decode()
        self.assertIn(f'class="nueva" href="{reverse("facturas:nueva")}"', html)

    def test_un_usuario_sin_nueva_no_la_ve(self):
        u = usuario('ver', grupo_con('Ver', 'facturas.view_factura'))
        self.client.force_login(u)
        self.assertNotIn(reverse('facturas:nueva'), self.client.get(reverse('facturas:lista')).content.decode())
