"""Pantalla de Bitácora (solo lectura): permiso, agrupación por día, antes → después y filtros."""
import datetime

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from catalogos.models import FormaPago
from clientes.models import Cliente
from facturas import servicios
from facturas.tests import Base, D, items
from nucleo.pruebas import grupo_con, usuario

from .models import Bitacora


def entrada(user, tabla, registro_id, accion, antes=None, despues=None, motivo='', dias_atras=0, hora=12):
    b = Bitacora.objects.create(usuario=user, tabla=tabla, registro_id=registro_id, accion=accion, antes=antes, despues=despues, motivo=motivo)
    momento = timezone.localtime().replace(hour=hora, minute=5, second=0, microsecond=0) - datetime.timedelta(days=dias_atras)
    Bitacora.objects.filter(pk=b.pk).update(fecha=momento)
    return b


class BitacoraTests(Base):
    def setUp(self):
        super().setUp()
        self.marta = usuario('marta', 'Administrador')
        self.client.force_login(self.admin)
        self.url = reverse('ajustes:bitacora')

    def test_permiso_en_el_backend_y_en_el_menu(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertContains(self.client.get(reverse('ajustes:menu')), self.url)
        sin = usuario('sin', grupo_con('Sin bitacora', 'catalogos.gestionar_ajustes'))
        self.client.force_login(sin)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertNotContains(self.client.get(reverse('ajustes:menu')), self.url)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_es_solo_lectura(self):
        for metodo in (self.client.post, self.client.put, self.client.delete):
            self.assertEqual(metodo(self.url).status_code, 405)

    def test_agrupa_por_dia(self):
        entrada(self.admin, 'catalogos_zona', 1, 'crear', despues={'nombre': 'Valencia'})
        entrada(self.admin, 'catalogos_zona', 2, 'crear', despues={'nombre': 'Coro'}, dias_atras=1)
        entrada(self.admin, 'catalogos_zona', 3, 'crear', despues={'nombre': 'Mérida'}, dias_atras=3)
        html = self.client.get(self.url).content.decode()
        self.assertIn('Hoy,', html)
        self.assertIn('Ayer,', html)
        self.assertLess(html.index('Valencia'), html.index('Coro'))
        self.assertLess(html.index('Coro'), html.index('Mérida'))
        self.assertIn('Creó la zona', html)

    def test_muestra_antes_y_despues(self):
        entrada(self.admin, 'clientes_cliente', self.cliente.pk, 'editar', antes={'nombre': 'Andrea', 'numero': '5512830', 'apellido': 'Camargo'},
                despues={'nombre': 'Andrea', 'numero': '5512999', 'apellido': 'Camargo'})
        html = self.client.get(self.url).content.decode()
        self.assertIn('5512830', html)
        self.assertIn('5512999', html)
        self.assertIn('→', html)
        self.assertNotIn('Apellido', html)  # lo que no cambió no se lista

    def test_estado_y_desactivar_muestran_nombres_y_motivo(self):
        f = self.emitida()
        from catalogos.models import EstadoPedido
        e1, e2 = EstadoPedido.objects.order_by('orden')[:2]
        servicios.cambiar_estado(self.admin, f, e2, 'salió')
        entrada(self.admin, 'catalogos_categoria', 1, 'desactivar', antes={'nombre': 'Zara', 'activo': True}, despues={'nombre': 'Zara', 'activo': False},
                motivo='ya no trae pedidos de ahí')
        html = self.client.get(self.url).content.decode()
        self.assertIn(e1.nombre, html)
        self.assertIn(e2.nombre, html)
        self.assertIn(f.codigo, html)
        self.assertIn('Desactivó la tienda', html)
        self.assertIn('Motivo: ya no trae pedidos de ahí', html)

    def test_abonos_aparecen_con_su_factura(self):
        f = self.emitida(items=items(('Vestido', 1, '100.00')), descuento_valor=D('0'), envio=D('0'))
        zelle = FormaPago.objects.get(nombre='Zelle')
        a = servicios.registrar_abono(self.admin, f, {'moneda': 'USD', 'monto': D('25'), 'forma_pago': zelle, 'referencia': '1'})
        servicios.anular_abono(self.admin, a, 'se registró en la factura equivocada')
        html = self.client.get(self.url).content.decode()
        self.assertIn('Registró un abono en', html)
        self.assertIn('Anuló un abono en', html)
        self.assertIn('25,00 $', html)
        self.assertIn('Zelle', html)
        self.assertIn(reverse('facturas:detalle', args=[f.pk]), html)
        self.assertIn('Motivo: se registró en la factura equivocada', html)

    def test_filtros(self):
        entrada(self.admin, 'catalogos_zona', 1, 'crear', despues={'nombre': 'Valencia'}, dias_atras=5)
        entrada(self.marta, 'clientes_cliente', 9, 'editar', antes={'nombre': 'Luisa'}, despues={'nombre': 'Luisita'})
        entrada(self.marta, 'auth_user', 7, 'crear', despues={'username': 'rosa', 'first_name': 'Rosa', 'last_name': 'Pineda'})
        def ver(**p):
            return self.client.get(self.url, p).content.decode()
        html = ver(usuario=self.marta.pk)
        self.assertIn('Luisita', html)
        self.assertNotIn('Valencia', html)
        html = ver(modulo='Zonas')
        self.assertIn('Valencia', html)
        self.assertNotIn('Luisita', html)
        desde = (timezone.localdate() - datetime.timedelta(days=2)).isoformat()
        html = ver(desde=desde)
        self.assertNotIn('Valencia', html)
        self.assertIn('Luisita', html)
        hasta = (timezone.localdate() - datetime.timedelta(days=3)).isoformat()
        html = ver(hasta=hasta)
        self.assertIn('Valencia', html)
        self.assertNotIn('Luisita', html)
        html = ver(q='pineda')
        self.assertIn('Rosa', html)
        self.assertNotIn('Valencia', html)
        self.assertContains(self.client.get(self.url, {'q': 'zzzzzz'}), 'Sin movimientos')
        self.assertEqual(self.client.get(self.url, {'usuario': 'abc', 'desde': 'no-fecha', 'modulo': 'X'}).status_code, 200)

    def test_pagina_de_mas_movimientos(self):
        for i in range(70):
            entrada(self.admin, 'catalogos_zona', i, 'crear', despues={'nombre': f'Zona{i:03d}'})
        self.assertContains(self.client.get(self.url), 'pagina=2')
        self.assertEqual(self.client.get(self.url, {'pagina': 2}).status_code, 200)
        self.assertEqual(self.client.get(self.url, {'pagina': 'x'}).status_code, 200)
