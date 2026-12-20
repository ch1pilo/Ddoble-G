from datetime import timedelta
from decimal import Decimal
from unittest import mock

import requests
from django.contrib.auth.models import Group, User
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from bitacora.models import Bitacora
from nucleo.pruebas import grupo_ayudante, grupo_con, usuario
from catalogos.models import Configuracion
from tasas import servicios
from tasas.models import TasaCambio


def respuesta(promedio):
    r = mock.Mock()
    r.raise_for_status.return_value = None
    r.json.return_value = {'fuente': 'oficial', 'nombre': 'Oficial', 'promedio': promedio,
                           'fechaActualizacion': '2026-12-12T16:00:00.000Z'}
    return r


def falso_get(url, timeout=None):
    return respuesta(245.6 if 'dolares' in url else 290.1234)


class ServicioTasaTests(TestCase):
    @mock.patch('tasas.servicios.requests.get', side_effect=falso_get)
    def test_parsea_dolarapi_y_guarda(self, _):
        resultado = servicios.actualizar_tasas_desde_api()
        self.assertEqual(resultado, {'bcv_usd': 'guardada', 'bcv_eur': 'guardada'})
        self.assertEqual(TasaCambio.objects.get(fuente='bcv_usd').valor, Decimal('245.6000'))
        self.assertEqual(TasaCambio.objects.get(fuente='bcv_eur').valor, Decimal('290.1234'))

    @mock.patch('tasas.servicios.requests.get', side_effect=falso_get)
    def test_sin_cambios_no_duplica(self, _):
        servicios.actualizar_tasas_desde_api()
        resultado = servicios.actualizar_tasas_desde_api()
        self.assertEqual(resultado, {'bcv_usd': 'sin_cambios', 'bcv_eur': 'sin_cambios'})
        self.assertEqual(TasaCambio.objects.count(), 2)

    @mock.patch('tasas.servicios.requests.get', side_effect=requests.ConnectionError('sin red'))
    def test_si_falla_la_red_no_lanza(self, _):
        with self.assertLogs('tasas.servicios', 'ERROR'):
            resultado = servicios.actualizar_tasas_desde_api()
        self.assertEqual(resultado, {'bcv_usd': 'error', 'bcv_eur': 'error'})
        self.assertEqual(TasaCambio.objects.count(), 0)

    @mock.patch('tasas.servicios.requests.get', return_value=respuesta(0))
    def test_tasa_cero_se_rechaza(self, _):
        with self.assertLogs('tasas.servicios', 'ERROR'):
            self.assertEqual(servicios.actualizar_tasas_desde_api()['bcv_usd'], 'error')

    @mock.patch('tasas.servicios.requests.get', side_effect=falso_get)
    def test_comando_actualizar_tasa(self, _):
        from django.core.management import call_command
        call_command('actualizar_tasa', stdout=mock.Mock())
        self.assertEqual(TasaCambio.objects.count(), 2)


class TasaVigenteTests(TestCase):
    def setUp(self):
        ahora = timezone.now()
        TasaCambio.objects.create(fuente='bcv_usd', valor=Decimal('245.6'), fecha=ahora.date(), consultada=ahora)
        TasaCambio.objects.create(fuente='bcv_eur', valor=Decimal('290'), fecha=ahora.date(), consultada=ahora)
        self.admin = usuario('georgina', 'Administrador')

    def test_por_defecto_bcv_dolar(self):
        self.assertEqual(servicios.tasa_vigente().valor, Decimal('245.6'))

    def test_respeta_fuente_euro(self):
        servicios.cambiar_fuente(self.admin, 'bcv_eur')
        self.assertEqual(servicios.tasa_vigente().fuente, 'bcv_eur')

    def test_respeta_fuente_propia(self):
        servicios.registrar_tasa_propia(self.admin, '250,50')
        servicios.cambiar_fuente(self.admin, 'propia')
        vigente = servicios.tasa_vigente()
        self.assertEqual(vigente.fuente, 'propia')
        self.assertEqual(vigente.valor, Decimal('250.5000'))

    def test_vigente_es_la_mas_reciente_de_la_fuente(self):
        servicios.registrar_tasa_propia(self.admin, '250')
        servicios.registrar_tasa_propia(self.admin, '255')
        Configuracion.objects.filter(clave='fuente_tasa').update(valor='propia')
        self.assertEqual(servicios.tasa_vigente().valor, Decimal('255'))

    def test_sin_tasa_para_la_fuente_da_error_claro(self):
        Configuracion.objects.filter(clave='fuente_tasa').update(valor='propia')
        with self.assertRaises(servicios.SinTasaError):
            servicios.tasa_vigente()

    def test_tasa_propia_invalida(self):
        for malo in ['', '0', '-5', 'abc']:
            with self.assertRaises(servicios.ReglaNegocioError):
                servicios.registrar_tasa_propia(self.admin, malo)

    def test_bitacora_de_tasa_propia_y_fuente(self):
        t = servicios.registrar_tasa_propia(self.admin, '250')
        self.assertTrue(Bitacora.objects.filter(tabla='tasas_tasacambio', registro_id=t.pk, accion='crear', usuario=self.admin).exists())
        servicios.cambiar_fuente(self.admin, 'propia')
        b = Bitacora.objects.get(tabla='catalogos_configuracion', accion='editar')
        self.assertEqual(b.antes['valor'], 'bcv_usd')
        self.assertEqual(b.despues['valor'], 'propia')


class PermisosTasaTests(TestCase):
    def setUp(self):
        self.ayudante = usuario('ayudante', grupo_ayudante())
        self.admin = usuario('georgina', 'Administrador')

    def test_ayudante_no_registra_tasa_propia_servicio(self):
        with self.assertRaises(PermissionDenied):
            servicios.registrar_tasa_propia(self.ayudante, '250')
        self.assertEqual(TasaCambio.objects.count(), 0)

    def test_ayudante_403_en_tasa_propia_y_fuente(self):
        self.client.force_login(self.ayudante)
        self.assertEqual(self.client.post(reverse('tasas:propia'), {'valor': '250'}).status_code, 403)
        self.assertEqual(self.client.post(reverse('tasas:fuente'), {'fuente': 'propia'}).status_code, 403)
        self.assertEqual(TasaCambio.objects.count(), 0)

    def test_ayudante_ve_la_pantalla_sin_el_formulario_propio(self):
        self.client.force_login(self.ayudante)
        r = self.client.get(reverse('tasas:tasa'))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'Registrar tasa propia')

    def test_administrador_registra_tasa_propia(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse('tasas:propia'), {'valor': '251,25'})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(TasaCambio.objects.get().valor, Decimal('251.2500'))
        self.assertContains(self.client.get(reverse('tasas:tasa')), 'Registrar tasa propia')


class ActualizarTasaPermisoTests(TestCase):
    def test_actualizar_exige_permiso_actualizar_tasa(self):
        ayud = usuario('ayud', grupo_ayudante())
        self.client.force_login(ayud)
        self.assertEqual(self.client.post(reverse('tasas:actualizar')).status_code, 403)
        g = grupo_con('Tasas', 'tasas.view_tasacambio', 'tasas.actualizar_tasa')
        con = usuario('con', g)
        self.client.force_login(con)
        with mock.patch.object(servicios, 'actualizar_tasas_desde_api', return_value={'bcv_usd': 'guardada', 'bcv_eur': 'guardada'}):
            self.assertEqual(self.client.post(reverse('tasas:actualizar')).status_code, 302)
