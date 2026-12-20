from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from bitacora.models import Bitacora
from nucleo.pruebas import grupo_ayudante, grupo_con, usuario
from catalogos.models import Categoria, Configuracion, EscalaDescuento, EstadoPedido, FormaPago, Pais, PrefijoTelefono, Zona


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
                         {'Pago móvil', 'Zelle', 'Efectivo $', 'Efectivo Bs', 'Binance'} | {'Transferencia'})
        self.assertEqual(Configuracion.obtener('fuente_tasa'), 'bcv_usd')
        self.assertEqual(Configuracion.obtener('nombre_tienda'), 'Doble G Collection')
        self.assertEqual(Configuracion.obtener('telefono_tienda'), '+584127802731')

    def test_escala_de_descuento_vacia(self):
        self.assertEqual(EscalaDescuento.objects.count(), 0)

    def test_solo_existe_el_grupo_administrador(self):
        self.assertEqual(list(Group.objects.values_list('name', flat=True)), ['Administrador'])

    def test_administrador_tiene_todo_sin_delete(self):
        admin = Group.objects.get(name='Administrador')
        permisos_admin = set(admin.permissions.values_list('codename', flat=True))
        self.assertTrue({'gestionar_ajustes', 'registrar_tasa_propia', 'cambiar_fuente_tasa', 'actualizar_tasa',
                         'desactivar_cliente', 'gestionar_grupos'} <= permisos_admin)
        self.assertFalse([p for p in permisos_admin if p.startswith('delete_')])


class AjustesPermisosTests(TestCase):
    def setUp(self):
        self.admin = usuario('georgina', 'Administrador')
        self.ayudante = usuario('ayudante', grupo_ayudante())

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
        for url in ['/ajustes/', '/ajustes/tiendas/', '/ajustes/estados/', '/ajustes/escalas/', '/ajustes/zonas/',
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
            'grupo': grupo_ayudante().pk, 'password1': 'Clave-Segura-2026', 'password2': 'Clave-Segura-2026'})
        self.assertEqual(r.status_code, 302)
        u = User.objects.get(username='nueva')
        self.assertEqual(list(u.groups.values_list('name', flat=True)), ['Ayudante de prueba'])
        self.assertTrue(Bitacora.objects.filter(tabla='auth_user', registro_id=u.pk, accion='crear').exists())

    def test_desactivar_usuario_exige_motivo(self):
        u = usuario('ayudante', grupo_ayudante())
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


class GruposTests(TestCase):
    def setUp(self):
        self.admin = usuario('georgina', 'Administrador')
        self.client.force_login(self.admin)

    def crear(self, nombre='Cobranza', permisos=('clientes.view_cliente', 'tasas.view_tasacambio')):
        return self.client.post('/ajustes/grupos/nuevo/', {'nombre': nombre, 'permisos': list(permisos)})

    def test_crear_grupo_con_permisos_y_bitacora(self):
        r = self.crear()
        self.assertEqual(r.status_code, 302)
        g = Group.objects.get(name='Cobranza')
        self.assertEqual(set(g.permissions.values_list('codename', flat=True)), {'view_cliente', 'view_tasacambio'})
        b = Bitacora.objects.get(tabla='auth_group', registro_id=g.pk, accion='crear')
        self.assertEqual(b.despues['permisos'], ['clientes.view_cliente', 'tasas.view_tasacambio'])

    def test_no_acepta_permisos_de_borrado_ni_fuera_del_catalogo(self):
        for malo in ('clientes.delete_cliente', 'auth.delete_user', 'auth.change_group'):
            r = self.crear(nombre='Malo', permisos=('clientes.view_cliente', malo))
            self.assertEqual(r.status_code, 200)
            self.assertFalse(Group.objects.filter(name='Malo').exists(), malo)

    def test_la_pantalla_no_muestra_permisos_delete(self):
        r = self.client.get('/ajustes/grupos/nuevo/')
        self.assertNotContains(r, 'delete_')
        self.assertContains(r, 'clientes.view_cliente')

    def test_nombre_obligatorio_y_unico(self):
        self.assertEqual(self.crear(nombre='  ').status_code, 200)
        self.crear()
        self.assertEqual(self.crear(nombre='cobranza').status_code, 200)
        self.assertEqual(Group.objects.filter(name__iexact='cobranza').count(), 1)

    def test_editar_grupo_cambia_permisos_y_deja_antes_y_despues(self):
        self.crear()
        g = Group.objects.get(name='Cobranza')
        self.client.post(f'/ajustes/grupos/{g.pk}/', {'nombre': 'Cobranza 2', 'permisos': ['clientes.add_cliente']})
        g.refresh_from_db()
        self.assertEqual(g.name, 'Cobranza 2')
        self.assertEqual(list(g.permissions.values_list('codename', flat=True)), ['add_cliente'])
        b = Bitacora.objects.get(tabla='auth_group', registro_id=g.pk, accion='editar')
        self.assertEqual(b.antes['nombre'], 'Cobranza')
        self.assertEqual(b.despues['permisos'], ['clientes.add_cliente'])

    def test_sin_permiso_gestionar_grupos_es_403(self):
        u = usuario('otra', grupo_ayudante())
        self.client.force_login(u)
        for url in ['/ajustes/grupos/', '/ajustes/grupos/nuevo/']:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.crear().status_code, 403)
        self.assertFalse(Group.objects.filter(name='Cobranza').exists())

    def test_desactivar_grupo_exige_motivo_y_quita_permisos_a_sus_usuarios(self):
        g = grupo_con('Cobranza', 'clientes.view_cliente')
        u = usuario('cobra', g)
        self.assertTrue(User.objects.get(pk=u.pk).has_perm('clientes.view_cliente'))
        self.client.post(f'/ajustes/grupos/{g.pk}/desactivar/', {'motivo': ' '})
        self.assertTrue(User.objects.get(pk=u.pk).has_perm('clientes.view_cliente'))
        self.client.post(f'/ajustes/grupos/{g.pk}/desactivar/', {'motivo': 'Ya no se usa'})
        self.assertFalse(User.objects.get(pk=u.pk).has_perm('clientes.view_cliente'))
        self.client.force_login(u)
        self.assertEqual(self.client.get('/clientes/').status_code, 403)
        self.assertEqual(Bitacora.objects.get(tabla='auth_group', accion='desactivar').motivo, 'Ya no se usa')
        self.client.force_login(self.admin)
        self.client.post(f'/ajustes/grupos/{g.pk}/activar/')
        self.assertTrue(User.objects.get(pk=u.pk).has_perm('clientes.view_cliente'))

    def test_no_puede_desactivar_su_propio_grupo(self):
        admin_g = Group.objects.get(name='Administrador')
        self.client.post(f'/ajustes/grupos/{admin_g.pk}/desactivar/', {'motivo': 'x'})
        self.assertTrue(User.objects.get(pk=self.admin.pk).has_perm('catalogos.gestionar_ajustes'))

    def test_el_formulario_de_usuario_no_ofrece_grupos_inactivos(self):
        g = grupo_con('Viejo', 'clientes.view_cliente')
        self.client.post(f'/ajustes/grupos/{g.pk}/desactivar/', {'motivo': 'obsoleto'})
        self.assertNotContains(self.client.get('/ajustes/usuarios/nuevo/'), f'<option value="{g.pk}"')
        r = self.client.post('/ajustes/usuarios/nuevo/', {'username': 'x1', 'grupo': g.pk,
                                                          'password1': 'Clave-Segura-2026', 'password2': 'Clave-Segura-2026'})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username='x1').exists())

    def test_nada_de_rutas_para_borrar_grupos(self):
        g = grupo_con('Cobranza')
        self.assertEqual(self.client.post(f'/ajustes/grupos/{g.pk}/eliminar/').status_code, 404)
