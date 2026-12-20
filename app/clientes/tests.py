from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from bitacora import servicios as bit
from bitacora.models import Bitacora
from catalogos.models import Pais, PrefijoTelefono, Zona
from clientes.forms import ClienteForm
from clientes.models import Cliente


def usuario(nombre, grupo):
    u = User.objects.create_user(nombre, password='clave-de-prueba-123')
    u.groups.add(Group.objects.get(name=grupo))
    return u


class ClienteBase(TestCase):
    def setUp(self):
        self.admin = usuario('georgina', 'Administrador')
        self.ayudante = usuario('ayudante', 'Ayudante')
        self.pais = Pais.objects.get(codigo='+58')
        self.p424 = PrefijoTelefono.objects.get(pais=self.pais, codigo='424')
        self.zona = Zona.objects.get(nombre='Maracaibo')

    def datos(self, **extra):
        d = {'nombre': 'Ana', 'apellido': 'Pérez', 'pais': self.pais.pk, 'prefijo_telefono': self.p424.pk,
             'numero': '6123456', 'zona': self.zona.pk}
        d.update(extra)
        return d

    def crear(self, **extra):
        form = ClienteForm(self.datos(**extra))
        self.assertTrue(form.is_valid(), form.errors)
        return bit.guardar_formulario(self.admin, form)


class ReglasClienteTests(ClienteBase):
    def test_telefono_completo_y_whatsapp(self):
        c = self.crear()
        self.assertEqual(c.telefono, '+58 424-6123456')
        self.assertEqual(c.whatsapp, '584246123456')

    def test_telefono_duplicado_rechazado(self):
        self.crear()
        form = ClienteForm(self.datos(nombre='Otra'))
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors['numero'], ['Este teléfono ya es de Ana Pérez.'])

    def test_telefono_duplicado_rechazado_en_el_modelo(self):
        self.crear()
        otro = Cliente(nombre='B', apellido='C', prefijo_telefono=self.p424, numero='6123456', zona=self.zona)
        with self.assertRaises(Exception):
            otro.full_clean()

    def test_editar_el_mismo_cliente_no_choca_consigo_mismo(self):
        c = self.crear()
        form = ClienteForm(self.datos(nombre='Ana María'), instance=c)
        self.assertTrue(form.is_valid(), form.errors)

    def test_numero_distinto_de_7_digitos_rechazado(self):
        for malo in ['123456', '12345678', '12a4567', '']:
            form = ClienteForm(self.datos(numero=malo))
            self.assertFalse(form.is_valid(), malo)
            self.assertIn('numero', form.errors)
        self.assertEqual(ClienteForm(self.datos(numero='123456')).errors['numero'], ['El número debe tener 7 dígitos.'])

    def test_prefijo_de_otro_pais_rechazado(self):
        otro = Pais.objects.create(nombre='Colombia', codigo='+57')
        form = ClienteForm(self.datos(pais=otro.pk))
        self.assertFalse(form.is_valid())

    def test_desactivar_sin_motivo_rechazado(self):
        c = self.crear()
        for motivo in ['', '   ', None]:
            with self.assertRaises(bit.ReglaNegocioError):
                bit.desactivar(self.admin, c, motivo)
        c.refresh_from_db()
        self.assertTrue(c.activo)

    def test_desactivar_con_motivo(self):
        c = self.crear()
        bit.desactivar(self.admin, c, 'Se mudó')
        c.refresh_from_db()
        self.assertFalse(c.activo)
        self.assertEqual(c.motivo_desactivacion, 'Se mudó')

    def test_no_hay_vista_para_borrar(self):
        c = self.crear()
        self.client.force_login(self.admin)
        r = self.client.post(f'/clientes/{c.pk}/eliminar/')
        self.assertEqual(r.status_code, 404)
        self.assertTrue(Cliente.objects.filter(pk=c.pk).exists())


class BitacoraClienteTests(ClienteBase):
    def test_bitacora_crear_editar_desactivar_activar(self):
        c = self.crear()
        b = Bitacora.objects.get(tabla='clientes_cliente', registro_id=c.pk, accion='crear')
        self.assertEqual(b.usuario, self.admin)
        self.assertIsNone(b.antes)
        self.assertEqual(b.despues['nombre'], 'Ana')

        form = ClienteForm(self.datos(nombre='Ana María'), instance=Cliente.objects.get(pk=c.pk))
        self.assertTrue(form.is_valid())
        bit.guardar_formulario(self.admin, form)
        b = Bitacora.objects.get(registro_id=c.pk, accion='editar')
        self.assertEqual(b.antes['nombre'], 'Ana')
        self.assertEqual(b.despues['nombre'], 'Ana María')

        bit.desactivar(self.admin, c, 'Pidió salir')
        b = Bitacora.objects.get(registro_id=c.pk, accion='desactivar')
        self.assertEqual(b.motivo, 'Pidió salir')
        self.assertTrue(b.antes['activo'])
        self.assertFalse(b.despues['activo'])

        bit.activar(self.admin, c)
        self.assertTrue(Bitacora.objects.filter(registro_id=c.pk, accion='activar').exists())

    def test_bitacora_via_vistas(self):
        self.client.force_login(self.ayudante)
        r = self.client.post(reverse('clientes:nuevo'), self.datos())
        self.assertEqual(r.status_code, 302)
        c = Cliente.objects.get()
        self.assertTrue(Bitacora.objects.filter(registro_id=c.pk, accion='crear', usuario=self.ayudante).exists())


class PermisosClienteTests(ClienteBase):
    def test_ayudante_crea_y_edita_pero_no_desactiva(self):
        c = self.crear()
        self.client.force_login(self.ayudante)
        self.assertEqual(self.client.get(reverse('clientes:lista')).status_code, 200)
        self.assertEqual(self.client.get(reverse('clientes:editar', args=[c.pk])).status_code, 200)
        r = self.client.post(reverse('clientes:desactivar', args=[c.pk]), {'motivo': 'x'})
        self.assertEqual(r.status_code, 403)
        c.refresh_from_db()
        self.assertTrue(c.activo)

    def test_administrador_desactiva_desde_la_vista_y_pide_motivo(self):
        c = self.crear()
        self.client.force_login(self.admin)
        self.client.post(reverse('clientes:desactivar', args=[c.pk]), {'motivo': ''})
        c.refresh_from_db()
        self.assertTrue(c.activo)
        self.client.post(reverse('clientes:desactivar', args=[c.pk]), {'motivo': 'Duplicado'})
        c.refresh_from_db()
        self.assertFalse(c.activo)

    def test_sin_sesion_va_al_login(self):
        r = self.client.get(reverse('clientes:lista'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/entrar/', r['Location'])

    def test_buscador_por_nombre_y_telefono(self):
        self.crear()
        self.crear(nombre='Luisa', apellido='Gómez', numero='7654321')
        self.client.force_login(self.admin)
        url = reverse('clientes:lista')
        self.assertContains(self.client.get(url, {'q': 'luis'}), 'Luisa')
        self.assertNotContains(self.client.get(url, {'q': 'luis'}), 'Ana Pérez')
        self.assertContains(self.client.get(url, {'q': '4246123456'}), 'Ana Pérez')
        self.assertContains(self.client.get(url, {'q': '6123456'}), 'Ana Pérez')
