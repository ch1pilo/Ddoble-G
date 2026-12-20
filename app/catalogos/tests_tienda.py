"""Datos de la tienda (logo en WebP, RIF, dirección, nota), países con prefijos y usuarios."""
import io
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from bitacora.models import Bitacora
from catalogos.models import Configuracion, Pais, Zona
from catalogos.tienda import datos_tienda
from nucleo.pruebas import grupo_con, usuario

MEDIA = tempfile.mkdtemp(prefix='media-prueba-')


def png(ancho=40, alto=20):
    buf = io.BytesIO()
    Image.new('RGBA', (ancho, alto), (131, 165, 202, 255)).save(buf, 'PNG')
    return SimpleUploadedFile('logo.png', buf.getvalue(), content_type='image/png')


@override_settings(MEDIA_ROOT=MEDIA)
class DatosTiendaTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.admin = usuario('georgina', 'Administrador')
        self.client.force_login(self.admin)
        self.url = reverse('ajustes:comprobante')

    def datos(self, **extra):
        d = {'nombre_tienda': 'Doble G collection', 'telefono_tienda': '+58 412 5512830', 'rif_tienda': '', 'direccion_tienda': 'Maracaibo, Zulia',
             'nota_pie': 'Gracias por tu compra'}
        d.update(extra)
        return d

    def test_guarda_todos_los_datos_en_la_bd_y_en_bitacora(self):
        r = self.client.post(self.url, self.datos(rif_tienda='J-12345678-9'))
        self.assertRedirects(r, self.url)
        t = datos_tienda()
        self.assertEqual((t['nombre'], t['telefono'], t['rif'], t['direccion'], t['nota']),
                         ('Doble G collection', '+584125512830', 'J-12345678-9', 'Maracaibo, Zulia', 'Gracias por tu compra'))
        self.assertTrue(Bitacora.objects.filter(tabla='catalogos_configuracion', accion='crear').exists())  # rif, dirección, nota: claves nuevas
        self.client.post(self.url, self.datos(nombre_tienda='Doble G'))
        conf = Configuracion.objects.get(clave='nombre_tienda')
        b = Bitacora.objects.filter(tabla='catalogos_configuracion', registro_id=conf.pk, accion='editar').first()
        self.assertEqual((b.antes['valor'], b.despues['valor']), ('Doble G collection', 'Doble G'))

    def test_rif_opcional_y_telefono_validado(self):
        self.assertEqual(self.client.post(self.url, self.datos()).status_code, 302)
        r = self.client.post(self.url, self.datos(telefono_tienda='abc'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'código de país')

    def test_logo_se_guarda_en_disco_como_webp(self):
        r = self.client.post(self.url, {**self.datos(), 'logo': png()})
        self.assertRedirects(r, self.url)
        ruta = Configuracion.obtener('logo_tienda')
        self.assertTrue(ruta.endswith('.webp'))
        with Image.open(f'{MEDIA}/{ruta}') as img:
            self.assertEqual(img.format, 'WEBP')
        self.assertEqual(datos_tienda()['logo_url'], f'/media/{ruta}')
        self.assertFalse(Configuracion.objects.get(clave='logo_tienda').valor.startswith('data:'))  # nunca la imagen en la BD

    def test_archivo_que_no_es_imagen_se_rechaza(self):
        falso = SimpleUploadedFile('logo.png', b'esto no es una imagen', content_type='image/png')
        r = self.client.post(self.url, {**self.datos(), 'logo': falso})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Configuracion.obtener('logo_tienda'), '')

    def test_sin_permiso_403(self):
        self.client.force_login(usuario('sin', grupo_con('Nada', 'facturas.view_factura')))
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, self.datos()).status_code, 403)

    def test_formulario_muestra_los_campos_de_la_maqueta(self):
        r = self.client.get(self.url)
        for texto in ['Nombre de la tienda', 'Teléfono', 'RIF (opcional)', 'Dirección corta', 'Logo', 'Nota al pie del comprobante', 'multipart/form-data']:
            self.assertContains(r, texto)


class AjustesRestantesTests(TestCase):
    def setUp(self):
        self.admin = usuario('georgina', 'Administrador')
        self.client.force_login(self.admin)

    def test_zonas_dicen_retiro_en_tienda(self):
        r = self.client.get(reverse('ajustes:lista', args=['zonas']))
        self.assertContains(r, 'Retiro en tienda')

    def test_paises_muestran_sus_prefijos_y_enlaces(self):
        r = self.client.get(reverse('ajustes:lista', args=['paises']))
        self.assertContains(r, 'Venezuela')
        self.assertContains(r, '+58')
        for prefijo in ['412', '414', '416', '424', '426', '261']:
            self.assertContains(r, f'<b>{prefijo}</b>')
        self.assertContains(r, 'Agregar prefijo')
        self.assertContains(r, 'Editar país')
        ve = Pais.objects.get(codigo='+58')
        self.assertContains(r, f'{reverse("ajustes:nuevo", args=["prefijos"])}?pais={ve.pk}')

    def test_nuevo_prefijo_llega_con_el_pais_elegido(self):
        ve = Pais.objects.get(codigo='+58')
        r = self.client.get(f'{reverse("ajustes:nuevo", args=["prefijos"])}?pais={ve.pk}')
        self.assertContains(r, f'<option value="{ve.pk}" selected>')

    def test_desactivar_pais_exige_motivo(self):
        p = Pais.objects.create(nombre='Panamá', codigo='+507')
        self.client.post(reverse('ajustes:desactivar', args=['paises', p.pk]), {'motivo': ''})
        p.refresh_from_db()
        self.assertTrue(p.activo)
        self.client.post(reverse('ajustes:desactivar', args=['paises', p.pk]), {'motivo': 'ya no se atiende'})
        p.refresh_from_db()
        self.assertFalse(p.activo)

    def test_formas_de_pago_con_moneda_y_referencia(self):
        r = self.client.get(reverse('ajustes:lista', args=['formas-pago']))
        self.assertContains(r, 'Moneda: Bolívares (Bs)')
        self.assertContains(r, 'Pide referencia: Sí')
        r = self.client.get(reverse('ajustes:nuevo', args=['formas-pago']))
        self.assertContains(r, 'name="moneda"')
        self.assertContains(r, 'name="pide_referencia"')

    def test_usuarios_muestran_grupo_tu_y_no_dejan_desactivarse(self):
        otro = usuario('marta', 'Administrador')
        r = self.client.get(reverse('ajustes:usuarios'))
        self.assertContains(r, 'Grupo: Administrador')
        self.assertContains(r, 'Tú')
        self.assertContains(r, 'No puedes desactivarte a ti misma')
        self.client.post(reverse('ajustes:usuario_desactivar', args=[self.admin.pk]), {'motivo': 'x'})
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.client.post(reverse('ajustes:usuario_desactivar', args=[otro.pk]), {'motivo': 'terminó la temporada'})
        r = self.client.get(reverse('ajustes:usuarios'))
        self.assertContains(r, 'Motivo: terminó la temporada')

    def test_menu_de_ajustes_completo_y_segun_permisos(self):
        r = self.client.get(reverse('ajustes:menu'))
        for texto in ['Datos de la tienda', 'Tiendas', 'Escala de descuento', 'Estados del pedido', 'Zonas', 'Formas de pago',
                      'Países y prefijos', 'Usuarios', 'Grupos y permisos', 'Bitácora']:
            self.assertContains(r, texto)
        solo = usuario('soloforma', grupo_con('Solo ajustes', 'catalogos.gestionar_ajustes'))
        self.client.force_login(solo)
        r = self.client.get(reverse('ajustes:menu'))
        self.assertContains(r, 'Zonas')
        for texto in ['Usuarios', 'Grupos y permisos', 'Bitácora']:
            self.assertNotContains(r, texto)
