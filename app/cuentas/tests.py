from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from bitacora.models import Bitacora
from catalogos.models import Categoria, Configuracion, EscalaDescuento, EstadoPedido, FormaPago, Pais, PrefijoTelefono, Zona


def usuario(nombre, grupo):
    u = User.objects.create_user(nombre, password='clave-de-prueba-123')
    u.groups.add(Group.objects.get(name=grupo))
    return u


class DatosInicialesTests(TestCase):
    def test_pais_y_prefijos(self):
        ve = Pais.objects.get(codigo='+58')
        self.assertEqual(ve.nombre, 'Venezuela')
        prefijos = dict(PrefijoTelefono.objects.filter(pais=ve).values_list('codigo', 'tipo'))
        self.assertEqual(prefijos, {'412': 'movil', '414': 'movil', '416': 'movil', '422': 'movil',
                                    '424': 'movil', '426': 'movil', '261': 'fijo'})

    def test_zonas(self):
        zonas = dict(Zona.objects.values_list('nombre', 'modalidad'))
        self.assertEqual(zonas, {'Maracaibo': 'retiro', 'San Francisco': 'envio', 'Cabimas': 'envio',
                                 'Caracas': 'envio', 'Valencia': 'envio', 'Otra ciudad': 'envio'})

    def test_categorias(self):
        s = Categoria.objects.get(prefijo='S')
        self.assertEqual(s.nombre, 'Shein')
        self.assertTrue(s.cuenta_compras)
        self.assertEqual(Categoria.objects.get(prefijo='T').nombre, 'Temu')
        a = Categoria.objects.get(prefijo='A')
        self.assertEqual(a.nombre, 'AliExpress y Amazon')
        self.assertFalse(Categoria.objects.exclude(prefijo='S').filter(cuenta_compras=True).exists())

    def test_estados_en_orden(self):
        estados = list(EstadoPedido.objects.order_by('orden').values_list('nombre', 'es_final'))
        self.assertEqual(estados, [('Pendiente por procesar', False), ('Pedido en vía', False),
                                   ('Disponible para retirar', False), ('Disponible para enviar', False),
                                   ('Entregado / enviado', True)])

    def test_formas_de_pago_y_configuracion(self):
        self.assertEqual(set(FormaPago.objects.values_list('nombre', flat=True)),
                         {'Pago móvil', 'Zelle', 'Efectivo $', 'Efectivo Bs', 'Binance'})
        self.assertEqual(Configuracion.obtener('fuente_tasa'), 'bcv_usd')
        self.assertEqual(Configuracion.obtener('nombre_tienda'), 'Doble G Collection')
        self.assertEqual(Configuracion.obtener('telefono_tienda'), '+584127802731')

    def test_escala_de_descuento_vacia(self):
        self.assertEqual(EscalaDescuento.objects.count(), 0)

    def test_grupos(self):
        admin = Group.objects.get(name='Administrador')
        ayudante = Group.objects.get(name='Ayudante')
        permisos_ayudante = set(ayudante.permissions.values_list('codename', flat=True))
        self.assertEqual(permisos_ayudante, {'view_cliente', 'add_cliente', 'change_cliente', 'view_tasacambio'})
        permisos_admin = set(admin.permissions.values_list('codename', flat=True))
        self.assertTrue({'gestionar_ajustes', 'registrar_tasa_propia', 'cambiar_fuente_tasa', 'desactivar_cliente'} <= permisos_admin)
        self.assertFalse([p for p in permisos_admin if p.startswith('delete_')])


class AjustesPermisosTests(TestCase):
    def setUp(self):
        self.admin = usuario('georgina', 'Administrador')
        self.ayudante = usuario('ayudante', 'Ayudante')

    def test_ayudante_no_entra_a_ajustes(self):
        self.client.force_login(self.ayudante)
        for url in ['/ajustes/', '/ajustes/zonas/', '/ajustes/zonas/nuevo/', '/ajustes/usuarios/', '/ajustes/comprobante/',
                    '/ajustes/usuarios/nuevo/']:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        r = self.client.post('/ajustes/zonas/nuevo/', {'nombre': 'Hack', 'modalidad': 'envio'})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(Zona.objects.filter(nombre='Hack').exists())

    def test_ayudante_no_ve_ajustes_en_la_navegacion(self):
        self.client.force_login(self.ayudante)
        self.assertNotContains(self.client.get('/clientes/'), '/ajustes/')

    def test_administrador_entra(self):
        self.client.force_login(self.admin)
        for url in ['/ajustes/', '/ajustes/categorias/', '/ajustes/estados/', '/ajustes/escalas/', '/ajustes/zonas/',
                    '/ajustes/paises/', '/ajustes/prefijos/', '/ajustes/formas-pago/', '/ajustes/comprobante/', '/ajustes/usuarios/']:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_catalogo_desconocido_404(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get('/ajustes/inventado/').status_code, 404)

    def test_crear_editar_y_desactivar_catalogo_con_bitacora(self):
        self.client.force_login(self.admin)
        r = self.client.post('/ajustes/zonas/nuevo/', {'nombre': 'Los Puertos', 'modalidad': 'envio'})
        self.assertEqual(r.status_code, 302)
        z = Zona.objects.get(nombre='Los Puertos')
        self.assertTrue(Bitacora.objects.filter(tabla='catalogos_zona', registro_id=z.pk, accion='crear').exists())
        self.client.post(f'/ajustes/zonas/{z.pk}/editar/', {'nombre': 'Los Puertos', 'modalidad': 'retiro'})
        self.assertTrue(Bitacora.objects.filter(registro_id=z.pk, accion='editar', tabla='catalogos_zona').exists())
        # sin motivo: rechazado
        self.client.post(f'/ajustes/zonas/{z.pk}/desactivar/', {'motivo': ' '})
        z.refresh_from_db()
        self.assertTrue(z.activo)
        self.client.post(f'/ajustes/zonas/{z.pk}/desactivar/', {'motivo': 'Ya no se atiende'})
        z.refresh_from_db()
        self.assertFalse(z.activo)
        self.assertEqual(z.motivo_desactivacion, 'Ya no se atiende')
        b = Bitacora.objects.get(registro_id=z.pk, accion='desactivar', tabla='catalogos_zona')
        self.assertEqual(b.motivo, 'Ya no se atiende')

    def test_desactivar_catalogo_sin_campo_motivo_deja_motivo_en_bitacora(self):
        self.client.force_login(self.admin)
        fp = FormaPago.objects.get(nombre='Binance')
        self.client.post(f'/ajustes/formas-pago/{fp.pk}/desactivar/', {'motivo': 'No se usa'})
        fp.refresh_from_db()
        self.assertFalse(fp.activo)
        self.assertEqual(Bitacora.objects.get(accion='desactivar', registro_id=fp.pk).motivo, 'No se usa')

    def test_no_hay_ruta_para_borrar_catalogos(self):
        self.client.force_login(self.admin)
        z = Zona.objects.get(nombre='Cabimas')
        self.assertEqual(self.client.post(f'/ajustes/zonas/{z.pk}/eliminar/').status_code, 404)
        self.assertTrue(Zona.objects.filter(pk=z.pk).exists())

    def test_escala_de_descuento_valida_porcentaje(self):
        self.client.force_login(self.admin)
        shein = Categoria.objects.get(prefijo='S')
        r = self.client.post('/ajustes/escalas/nuevo/', {'categoria': shein.pk, 'desde_compra': 3, 'porcentaje': '150'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(EscalaDescuento.objects.count(), 0)
        r = self.client.post('/ajustes/escalas/nuevo/', {'categoria': shein.pk, 'desde_compra': 3, 'porcentaje': '10'})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(EscalaDescuento.objects.count(), 1)

    def test_comprobante_guarda_y_registra(self):
        self.client.force_login(self.admin)
        r = self.client.post('/ajustes/comprobante/', {'nombre_tienda': 'Doble G', 'telefono_tienda': '+584141234567'})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Configuracion.obtener('nombre_tienda'), 'Doble G')
        self.assertTrue(Bitacora.objects.filter(tabla='catalogos_configuracion', accion='editar').exists())


class UsuariosTests(TestCase):
    def setUp(self):
        self.admin = usuario('georgina', 'Administrador')
        self.super = User.objects.create_superuser('root', password='clave-de-prueba-123')

    def test_crear_usuario_con_grupo(self):
        self.client.force_login(self.admin)
        r = self.client.post('/ajustes/usuarios/nuevo/', {
            'username': 'nueva', 'first_name': 'Nueva', 'last_name': 'Ayuda',
            'grupo': Group.objects.get(name='Ayudante').pk, 'password1': 'Clave-Segura-2026', 'password2': 'Clave-Segura-2026'})
        self.assertEqual(r.status_code, 302)
        u = User.objects.get(username='nueva')
        self.assertEqual(list(u.groups.values_list('name', flat=True)), ['Ayudante'])
        self.assertTrue(Bitacora.objects.filter(tabla='auth_user', registro_id=u.pk, accion='crear').exists())

    def test_desactivar_usuario_exige_motivo(self):
        u = usuario('ayudante', 'Ayudante')
        self.client.force_login(self.admin)
        self.client.post(f'/ajustes/usuarios/{u.pk}/desactivar/', {'motivo': ''})
        u.refresh_from_db()
        self.assertTrue(u.is_active)
        self.client.post(f'/ajustes/usuarios/{u.pk}/desactivar/', {'motivo': 'Ya no trabaja'})
        u.refresh_from_db()
        self.assertFalse(u.is_active)
        self.assertEqual(Bitacora.objects.get(tabla='auth_user', accion='desactivar').motivo, 'Ya no trabaja')

    def test_no_puede_tocar_superusuarios_ni_desactivarse(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(f'/ajustes/usuarios/{self.super.pk}/desactivar/', {'motivo': 'x'}).status_code, 404)
        self.client.post(f'/ajustes/usuarios/{self.admin.pk}/desactivar/', {'motivo': 'x'})
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_login_y_logout(self):
        r = self.client.post('/entrar/', {'username': 'georgina', 'password': 'clave-de-prueba-123'})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.client.get('/clientes/').status_code, 200)
        self.client.post('/salir/')
        self.assertEqual(self.client.get('/clientes/').status_code, 302)

    def test_login_incorrecto(self):
        r = self.client.post('/entrar/', {'username': 'georgina', 'password': 'mala'})
        self.assertContains(r, 'Usuario o contraseña incorrectos.')

    def test_usuario_desactivado_no_entra(self):
        self.admin.is_active = False
        self.admin.save()
        r = self.client.post('/entrar/', {'username': 'georgina', 'password': 'clave-de-prueba-123'})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)
