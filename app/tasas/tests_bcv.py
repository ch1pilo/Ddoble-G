"""La tasa oficial se lee directo de bcv.org.ve; DolarApi queda de respaldo."""
import datetime
from decimal import Decimal
from pathlib import Path
from unittest import mock

import requests
from django.test import TestCase

from . import bcv, servicios
from .models import TasaCambio

PORTADA = (Path(__file__).parent / 'datos_prueba' / 'bcv_portada.html').read_text(encoding='utf-8')


def respuesta_bcv(texto=PORTADA):
    r = mock.Mock(status_code=200, text=texto)
    r.raise_for_status.return_value = None
    return r


def respuesta_dolarapi(valor):
    r = mock.Mock(status_code=200)
    r.raise_for_status.return_value = None
    r.json.return_value = {'promedio': valor, 'fechaActualizacion': '2026-12-29T00:00:00-04:00'}
    return r


class LeerPortadaBcvTests(TestCase):
    def test_lee_dolar_euro_y_fecha_valor_del_recuadro_oficial(self):
        datos = bcv.leer_portada(PORTADA)
        self.assertEqual(datos[TasaCambio.Fuente.BCV_USD], (Decimal('950.6469'), datetime.date(2026, 12, 30)))
        self.assertEqual(datos[TasaCambio.Fuente.BCV_EUR], (Decimal('1014.4258'), datetime.date(2026, 12, 30)))

    def test_si_la_pagina_cambia_de_formato_avisa_con_error(self):
        with self.assertRaises(bcv.FormatoBcvError):
            bcv.leer_portada('<html>mantenimiento</html>')

    def test_la_conexion_verifica_el_certificado_con_el_intermedio_del_bcv(self):
        with mock.patch('tasas.bcv.requests.get', return_value=respuesta_bcv()) as get:
            bcv.consultar()
        verify = get.call_args.kwargs['verify']
        self.assertIsInstance(verify, str)
        intermedio = (Path(__file__).parent / 'certificados' / 'sectigo-public-server-authentication-ca-ov-r36.pem').read_text()
        self.assertIn(intermedio.strip(), Path(verify).read_text())


class ActualizarDesdeBcvTests(TestCase):
    def test_guarda_la_tasa_del_bcv_con_su_fecha_valor(self):
        with mock.patch('tasas.bcv.requests.get', return_value=respuesta_bcv()), \
             mock.patch('tasas.servicios.consultar_api', side_effect=AssertionError('no debe usar DolarApi')):
            resultado = servicios.actualizar_tasas_desde_api()
        self.assertEqual(resultado, {'bcv_usd': 'guardada', 'bcv_eur': 'guardada'})
        usd = TasaCambio.objects.get(fuente='bcv_usd')
        self.assertEqual((usd.valor, usd.fecha), (Decimal('950.6469'), datetime.date(2026, 12, 30)))
        self.assertEqual(servicios.tasa_vigente().valor, Decimal('950.6469'))

    def test_si_el_bcv_no_responde_usa_dolarapi(self):
        with mock.patch('tasas.bcv.consultar', side_effect=requests.ConnectionError('caído')), \
             mock.patch('tasas.servicios.requests.get', return_value=respuesta_dolarapi(950.0484)):
            resultado = servicios.actualizar_tasas_desde_api()
        self.assertEqual(resultado['bcv_usd'], 'guardada')
        self.assertEqual(TasaCambio.objects.get(fuente='bcv_usd').valor, Decimal('950.0484'))
