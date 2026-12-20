from django.core.exceptions import PermissionDenied
from django.urls import reverse

from bitacora.models import Bitacora
from bitacora.servicios import ReglaNegocioError
from catalogos.models import EstadoPedido
from nucleo.pruebas import grupo_con, usuario

from . import servicios
from .models import HistorialEstado
from .tests import Base


def orden_actual():
    return list(EstadoPedido.objects.order_by('orden', 'id').values_list('nombre', flat=True))


class PantallaEstadosTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def test_la_pantalla_lista_los_estados_en_orden(self):
        r = self.client.get(reverse('ajustes:estados'))
        self.assertEqual(r.status_code, 200)
        nombres = [e.nombre for e in r.context['estados']]
        self.assertEqual(nombres, orden_actual())

    def test_crear_agrega_al_final_con_orden_consecutivo(self):
        self.client.post(reverse('ajustes:estado_nuevo'), {'nombre': 'En revisión'})
        self.assertEqual(orden_actual()[-1], 'En revisión')
        nuevo = EstadoPedido.objects.get(nombre='En revisión')
        self.assertEqual((nuevo.orden, nuevo.es_final, nuevo.activo), (6, False, True))
        self.assertTrue(Bitacora.objects.filter(tabla='catalogos_estadopedido', registro_id=nuevo.pk, accion='crear').exists())

    def test_nombre_obligatorio_y_unico(self):
        self.client.post(reverse('ajustes:estado_nuevo'), {'nombre': ' '})
        self.client.post(reverse('ajustes:estado_nuevo'), {'nombre': 'pedido en vía'})
        self.assertEqual(EstadoPedido.objects.count(), 5)

    def test_renombrar_y_marcar_final(self):
        e = EstadoPedido.objects.get(nombre='Pedido en vía')
        self.client.post(reverse('ajustes:estado_editar', args=[e.pk]), {'nombre': 'En vía', 'es_final': 'on'})
        e.refresh_from_db()
        self.assertEqual((e.nombre, e.es_final), ('En vía', True))
        b = Bitacora.objects.get(tabla='catalogos_estadopedido', registro_id=e.pk, accion='editar')
        self.assertEqual((b.antes['nombre'], b.despues['nombre']), ('Pedido en vía', 'En vía'))

    def test_el_orden_no_se_escribe_a_mano(self):
        e = EstadoPedido.objects.get(nombre='Pedido en vía')
        self.client.post(reverse('ajustes:estado_editar', args=[e.pk]), {'nombre': 'Pedido en vía', 'orden': '99'})
        e.refresh_from_db()
        self.assertEqual(e.orden, 2)
        self.assertNotIn('name="orden"', self.client.get(reverse('ajustes:estados')).content.decode())

    def test_mover_con_flechas_intercambia_y_deja_bitacora(self):
        antes = orden_actual()
        e = EstadoPedido.objects.get(nombre=antes[2])
        self.client.post(reverse('ajustes:estado_mover', args=[e.pk, 'arriba']))
        self.assertEqual(orden_actual(), [antes[0], antes[2], antes[1], antes[3], antes[4]])
        self.client.post(reverse('ajustes:estado_mover', args=[e.pk, 'abajo']))
        self.assertEqual(orden_actual(), antes)
        self.assertEqual(sorted(EstadoPedido.objects.values_list('orden', flat=True)), [1, 2, 3, 4, 5])
        self.assertTrue(Bitacora.objects.filter(tabla='catalogos_estadopedido', registro_id=e.pk, accion='editar').exists())

    def test_los_extremos_no_se_mueven(self):
        antes = orden_actual()
        primero, ultimo = EstadoPedido.objects.get(nombre=antes[0]), EstadoPedido.objects.get(nombre=antes[-1])
        self.client.post(reverse('ajustes:estado_mover', args=[primero.pk, 'arriba']))
        self.client.post(reverse('ajustes:estado_mover', args=[ultimo.pk, 'abajo']))
        self.assertEqual(orden_actual(), antes)
        self.assertEqual(self.client.post(reverse('ajustes:estado_mover', args=[primero.pk, 'lado'])).status_code, 404)

    def test_mover_cambia_el_primer_estado_de_las_facturas_nuevas(self):
        antes = orden_actual()
        segundo = EstadoPedido.objects.get(nombre=antes[1])
        self.client.post(reverse('ajustes:estado_mover', args=[segundo.pk, 'arriba']))
        self.assertEqual(self.emitida().estado_pedido, segundo)

    def test_desactivar_con_motivo_y_reactivar(self):
        e = EstadoPedido.objects.get(nombre='Disponible para enviar')
        self.client.post(reverse('ajustes:estado_desactivar', args=[e.pk]), {'motivo': ' '})
        e.refresh_from_db()
        self.assertTrue(e.activo)
        self.client.post(reverse('ajustes:estado_desactivar', args=[e.pk]), {'motivo': 'no se usa'})
        e.refresh_from_db()
        self.assertEqual((e.activo, e.motivo_desactivacion), (False, 'no se usa'))
        self.assertEqual(Bitacora.objects.get(accion='desactivar', registro_id=e.pk).motivo, 'no se usa')
        self.client.post(reverse('ajustes:estado_activar', args=[e.pk]))
        e.refresh_from_db()
        self.assertEqual((e.activo, e.motivo_desactivacion), (True, ''))

    def test_no_se_desactiva_el_ultimo_estado_activo(self):
        for e in EstadoPedido.objects.order_by('orden')[:4]:
            self.client.post(reverse('ajustes:estado_desactivar', args=[e.pk]), {'motivo': 'x'})
        ultimo = EstadoPedido.objects.filter(activo=True).get()
        self.client.post(reverse('ajustes:estado_desactivar', args=[ultimo.pk]), {'motivo': 'x'})
        ultimo.refresh_from_db()
        self.assertTrue(ultimo.activo)

    def test_sin_permiso_403_y_sin_ruta_de_borrado(self):
        e = EstadoPedido.objects.first()
        sin = usuario('sin', grupo_con('Nada', 'facturas.view_factura'))
        self.client.force_login(sin)
        self.assertEqual(self.client.get(reverse('ajustes:estados')).status_code, 403)
        self.assertEqual(self.client.post(reverse('ajustes:estado_nuevo'), {'nombre': 'X'}).status_code, 403)
        self.assertEqual(self.client.post(reverse('ajustes:estado_mover', args=[e.pk, 'abajo'])).status_code, 403)
        self.assertEqual(self.client.post(reverse('ajustes:estado_desactivar', args=[e.pk]), {'motivo': 'x'}).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(f'/ajustes/estados/{e.pk}/eliminar/').status_code, 404)


class CambiarEstadoServicioTests(Base):
    def setUp(self):
        super().setUp()
        self.f = self.emitida()
        self.estados = list(EstadoPedido.objects.order_by('orden'))

    def test_cambia_y_deja_historial_y_bitacora(self):
        servicios.cambiar_estado(self.admin, self.f, self.estados[1], 'Salió hoy')
        self.f.refresh_from_db()
        self.assertEqual(self.f.estado_pedido, self.estados[1])
        h = HistorialEstado.objects.filter(factura=self.f).first()
        self.assertEqual((h.estado_anterior, h.estado_nuevo, h.usuario, h.nota), (self.estados[0], self.estados[1], self.admin, 'Salió hoy'))
        b = Bitacora.objects.get(tabla='facturas_factura', registro_id=self.f.pk, accion='estado')
        self.assertEqual((b.antes['estado_pedido_id'], b.despues['estado_pedido_id']), (self.estados[0].pk, self.estados[1].pk))

    def test_la_conversion_anota_el_primer_estado(self):
        h = HistorialEstado.objects.get(factura=self.f)
        self.assertEqual((h.estado_anterior, h.estado_nuevo), (None, self.estados[0]))

    def test_reglas(self):
        with self.assertRaises(ReglaNegocioError):
            servicios.cambiar_estado(self.admin, self.f, self.estados[0])  # ya está ahí
        inactivo = self.estados[2]
        inactivo.activo = False
        inactivo.save()
        with self.assertRaises(ReglaNegocioError):
            servicios.cambiar_estado(self.admin, self.f, inactivo)
        borrador = self.borrador()
        with self.assertRaises(ReglaNegocioError):
            servicios.cambiar_estado(self.admin, borrador, self.estados[1])
        anulada = self.emitida()
        servicios.anular(self.admin, anulada, 'x')
        with self.assertRaises(ReglaNegocioError):
            servicios.cambiar_estado(self.admin, anulada, self.estados[1])
        self.assertEqual(HistorialEstado.objects.filter(factura=self.f).count(), 1)

    def test_un_estado_final_ya_no_cambia(self):
        servicios.cambiar_estado(self.admin, self.f, self.estados[4])  # Entregado / enviado (final)
        with self.assertRaises(ReglaNegocioError):
            servicios.cambiar_estado(self.admin, self.f, self.estados[1])

    def test_exige_permiso(self):
        sin = usuario('sin', grupo_con('Ver', 'facturas.view_factura'))
        with self.assertRaises(PermissionDenied):
            servicios.cambiar_estado(sin, self.f, self.estados[1])


class CambiarEstadoPantallaTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        self.f = self.emitida()
        self.estados = list(EstadoPedido.objects.order_by('orden'))

    def test_cambiar_estado_desde_el_detalle_y_linea_de_tiempo(self):
        r = self.client.post(reverse('facturas:cambiar_estado', args=[self.f.pk]), {'estado': self.estados[1].pk, 'nota': 'Ya viene'})
        self.assertRedirects(r, reverse('facturas:detalle', args=[self.f.pk]))
        self.f.refresh_from_db()
        self.assertEqual(self.f.estado_pedido, self.estados[1])
        html = self.client.get(reverse('facturas:detalle', args=[self.f.pk])).content.decode()
        self.assertIn('class="tiempo"', html)
        self.assertIn('Ya viene', html)
        self.assertIn('georgina', html)
        self.assertLess(html.index(self.estados[1].nombre + '</b>'), html.index(self.estados[0].nombre + '</b>'))  # lo más nuevo arriba

    def test_estado_invalido_no_cambia_nada(self):
        self.client.post(reverse('facturas:cambiar_estado', args=[self.f.pk]), {'estado': 'abc'})
        self.client.post(reverse('facturas:cambiar_estado', args=[self.f.pk]), {'estado': 99999})
        self.f.refresh_from_db()
        self.assertEqual(self.f.estado_pedido, self.estados[0])

    def test_sin_permiso_403_y_sin_boton(self):
        ver = usuario('ver', grupo_con('Ver', 'facturas.view_factura'))
        self.client.force_login(ver)
        self.assertEqual(self.client.post(reverse('facturas:cambiar_estado', args=[self.f.pk]), {'estado': self.estados[1].pk}).status_code, 403)
        self.assertNotContains(self.client.get(reverse('facturas:detalle', args=[self.f.pk])), 'Cambiar estado')
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse('facturas:detalle', args=[self.f.pk])), 'Cambiar estado')

    def test_borrador_y_final_no_muestran_el_boton(self):
        d = self.borrador()
        self.assertNotContains(self.client.get(reverse('facturas:detalle', args=[d.pk])), 'Cambiar estado')
        servicios.cambiar_estado(self.admin, self.f, self.estados[4])
        self.assertNotContains(self.client.get(reverse('facturas:detalle', args=[self.f.pk])), 'Cambiar estado')
