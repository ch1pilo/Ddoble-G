"""Pedidos de Georgina (2026-12-22):
1. Archivar automáticamente las facturas pagadas (no salen en la lista activa, pero sí en Archivadas o con filtro Pagado).
2. Logo del comprobante incrustado como data URL + precalentamiento de html-to-image para Safari/WebKit (iPhone).
3. Contador de 15 días al llegar (Disponible para retirar / enviar) con alertas a los 10, 13 y 15 días.
4. Permiso `facturas.ver_total_por_cobrar` para que la empleada vea facturas sin ver el monto total a cobrar en el panel superior.
"""
from datetime import timedelta
import io
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from catalogos.models import Configuracion, EstadoPedido, FormaPago
from cuentas.catalogo_permisos import TODOS
from nucleo.pruebas import grupo_con, usuario

from . import comprobante, consultas, servicios
from .models import Factura
from .tests import Base, D, items

MEDIA_LOGO = tempfile.mkdtemp(prefix='media-logo-prueba-')


class ArchivarFacturasPagadasTests(Base):
    def setUp(self):
        super().setUp()
        self.zelle = FormaPago.objects.get(nombre='Zelle')
        self.f_activa = self.emitida(items=items(('Blusa', 1, '50.00')), descuento_valor=D('0'), envio=D('0'))
        self.f_pagada = self.emitida(items=items(('Vestido', 1, '80.00')), descuento_valor=D('0'), envio=D('0'))
        self.client.force_login(self.admin)

    def pagar_completa(self, factura):
        return servicios.registrar_abono(self.admin, factura, {
            'moneda': 'USD', 'monto': factura.saldo, 'forma_pago': self.zelle, 'referencia': '9999'})

    def test_por_defecto_georgina_decide_cuales_facturas_aprobadas_o_pagadas_archivar(self):
        # 1) Al pagar sin el interruptor automático, sigue visible hasta que Georgina decida archivarla
        self.pagar_completa(self.f_pagada)
        self.f_pagada.refresh_from_db()
        self.assertFalse(self.f_pagada.archivada)

        # 2) Georgina puede archivar tanto una factura pagada como una factura aprobada/emitida con saldo
        r_post = self.client.post(reverse('facturas:archivar', args=[self.f_pagada.pk]))
        self.assertRedirects(r_post, reverse('facturas:detalle', args=[self.f_pagada.pk]))
        self.f_pagada.refresh_from_db()
        self.assertTrue(self.f_pagada.archivada)

        # También puede archivar una factura aprobada (emitida) aunque no esté pagada del todo
        self.client.post(reverse('facturas:archivar', args=[self.f_activa.pk]))
        self.f_activa.refresh_from_db()
        self.assertTrue(self.f_activa.archivada)

        # Y puede desarchivar cualquiera cuando quiera volver a verla en Activas
        self.client.post(reverse('facturas:desarchivar', args=[self.f_activa.pk]))
        self.f_activa.refresh_from_db()
        self.assertFalse(self.f_activa.archivada)

        r = self.client.get(reverse('facturas:lista'))
        self.assertEqual([f.codigo for _, fs in r.context['grupos'] for f in fs], [self.f_activa.codigo])

        r_arch = self.client.get(reverse('facturas:lista'), {'tienda': 'archivadas'})
        self.assertEqual([f.codigo for _, fs in r_arch.context['grupos'] for f in fs], [self.f_pagada.codigo])

        # Un borrador sin aprobar no se puede archivar, y una empleada sin permiso recibe 403
        borr = self.borrador()
        self.client.post(reverse('facturas:archivar', args=[borr.pk]))
        borr.refresh_from_db()
        self.assertFalse(borr.archivada)

        empleada = usuario('emp_sin_arch', grupo_con('SinArchivar', 'facturas.view_factura'))
        self.client.force_login(empleada)
        self.assertEqual(self.client.post(reverse('facturas:archivar', args=[self.f_activa.pk])).status_code, 403)

    def test_con_interruptor_automatico_activo_se_archiva_sola_al_pagarse(self):
        Configuracion.objects.update_or_create(clave='archivar_pagadas_automatico', defaults={'valor': '1'})
        ab = self.pagar_completa(self.f_pagada)
        self.f_pagada.refresh_from_db()
        self.assertTrue(self.f_pagada.archivada)

        # Si se anula el abono y vuelve a tener saldo, se desarchiva sola
        servicios.anular_abono(self.admin, ab, 'error de monto')
        self.f_pagada.refresh_from_db()
        self.assertFalse(self.f_pagada.archivada)

    def test_en_la_ficha_del_cliente_sigue_apareciendo_su_historial(self):
        self.pagar_completa(self.f_pagada)
        r = self.client.get(reverse('clientes:ficha', args=[self.cliente.pk]))
        codigos = sorted(f.codigo for f in r.context['facturas'])
        self.assertEqual(codigos, sorted([self.f_activa.codigo, self.f_pagada.codigo]))


class PermisoTotalPorCobrarTests(Base):
    def test_empleada_sin_permiso_ve_facturas_pero_no_el_monto_total_por_cobrar(self):
        self.emitida(items=items(('Chaqueta', 1, '123.45')), descuento_valor=D('0'), envio=D('0'))

        # Admin sí ve el panel Por cobrar
        self.client.force_login(self.admin)
        html_admin = self.client.get(reverse('facturas:lista')).content.decode()
        self.assertIn('aria-label="Por cobrar"', html_admin)
        self.assertIn('Por cobrar', html_admin)

        # Empleada con permiso de ver facturas pero SIN ver_total_por_cobrar
        empleada = usuario('empleada', grupo_con('Empleada', 'facturas.view_factura'))
        self.client.force_login(empleada)
        r = self.client.get(reverse('facturas:lista'))
        html = r.content.decode()
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.context['por_cobrar'])
        self.assertNotIn('aria-label="Por cobrar"', html)
        self.assertIn('123,45 $', html)  # sí puede ver la factura individual

    def test_el_permiso_aparece_en_el_catalogo_de_grupos(self):
        self.assertIn('facturas.ver_total_por_cobrar', TODOS)
        self.client.force_login(self.admin)
        html = self.client.get('/ajustes/grupos/nuevo/').content.decode()
        self.assertIn('facturas.ver_total_por_cobrar', html)
        self.assertIn('Ver monto total por cobrar', html)


class AvisosQuinceDiasTests(Base):
    def setUp(self):
        super().setUp()
        self.f = self.emitida(items=items(('Cartera', 1, '45.00')), descuento_valor=D('0'), envio=D('0'))
        self.retirar = EstadoPedido.objects.get(nombre='Disponible para retirar')
        self.enviar = EstadoPedido.objects.get(nombre='Disponible para enviar')
        self.entregado = EstadoPedido.objects.get(nombre='Entregado / enviado')
        self.client.force_login(self.admin)

    def simular_dias(self, dias):
        """Coloca `disponible_desde` para que hoy sea exactamente el día `dias` (hoy = día 1)."""
        ayer_n = timezone.localdate() - timedelta(days=dias - 1)
        Factura.objects.filter(pk=self.f.pk).update(disponible_desde=ayer_n)
        self.f.refresh_from_db()

    def test_empieza_en_dia_1_al_pasar_a_disponible_y_alertas_10_13_15(self):
        self.assertIsNone(self.f.dias_guardada)
        servicios.cambiar_estado(self.admin, self.f, self.retirar)
        self.f.refresh_from_db()
        self.assertEqual(self.f.disponible_desde, timezone.localdate())
        self.assertEqual(self.f.dias_guardada, 1)
        self.assertEqual(self.f.aviso_guardado['etiqueta'], 'Día 1 de 15')
        self.assertEqual(self.f.aviso_guardado['mensaje'], '')

        # Si cambia entre Disponible para retirar y Disponible para enviar, NO reinicia la fecha de llegada
        ayer = timezone.localdate() - timedelta(days=4)
        Factura.objects.filter(pk=self.f.pk).update(disponible_desde=ayer)
        servicios.cambiar_estado(self.admin, self.f, self.enviar)
        self.f.refresh_from_db()
        self.assertEqual(self.f.disponible_desde, ayer)
        self.assertEqual(self.f.dias_guardada, 5)

        # Día 10
        self.simular_dias(10)
        self.assertEqual(self.f.aviso_guardado['mensaje'], 'Esta factura ya lleva 10 días guardada.')
        html10 = self.client.get(reverse('facturas:lista')).content.decode()
        self.assertIn('Esta factura ya lleva 10 días guardada.', html10)

        # Día 13
        self.simular_dias(13)
        self.assertEqual(self.f.aviso_guardado['mensaje'], 'Esta factura ya lleva 13 días guardada.')
        html13 = self.client.get(reverse('facturas:detalle', args=[self.f.pk])).content.decode()
        self.assertIn('Esta factura ya lleva 13 días guardada.', html13)

        # Día 15: último día de prórroga
        self.simular_dias(15)
        self.assertIn('Último día de prórroga', self.f.aviso_guardado['mensaje'])
        html15 = self.client.get(reverse('facturas:lista')).content.decode()
        self.assertIn('Último día de prórroga', html15)

        # Al entregar el pedido se limpia el aviso
        servicios.cambiar_estado(self.admin, self.f, self.entregado)
        self.f.refresh_from_db()
        self.assertIsNone(self.f.disponible_desde)
        self.assertIsNone(self.f.aviso_guardado)
        self.assertEqual(consultas.alertas_guardado()['n'], 0)


@override_settings(MEDIA_ROOT=MEDIA_LOGO)
class LogoComprobanteIphoneTests(Base):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_LOGO, ignore_errors=True)

    def test_comprobante_incrusta_el_logo_en_data_url_para_iphone(self):
        buf = io.BytesIO()
        Image.new('RGBA', (60, 30), (67, 40, 23, 255)).save(buf, 'PNG')
        subido = SimpleUploadedFile('logo.png', buf.getvalue(), content_type='image/png')
        self.client.force_login(self.admin)
        self.client.post(reverse('ajustes:comprobante'), {
            'nombre_tienda': 'Doble G Collection', 'telefono_tienda': '+584127802731',
            'rif_tienda': '', 'direccion_tienda': 'Maracaibo', 'nota_pie': '',
            'texto_saldo': 'Monto restante', 'numeracion_automatica_desde': '2000-01-01',
            'logo': subido,
        })
        self.assertTrue(Configuracion.obtener('logo_tienda').endswith('.webp'))
        f = self.emitida()
        datos = comprobante.datos(f)
        self.assertTrue(datos['tienda']['logo_data_url'].startswith('data:image/webp;base64,'))
        html = self.client.get(reverse('facturas:comprobante', args=[f.pk])).content.decode()
        self.assertIn('src="data:image/webp;base64,', html)
