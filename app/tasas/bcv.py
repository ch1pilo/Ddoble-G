"""Lectura directa del tipo de cambio oficial en la portada de bcv.org.ve (recuadro «Tipo de cambio de referencia»).

El BCV publica en la tarde la tasa que rige el próximo día hábil («Fecha Valor»); se guarda con esa fecha.
Su servidor envía un certificado intermedio equivocado: se agrega el correcto (Sectigo OV R36, público)
a los de certifi para verificar la conexión sin desactivar la seguridad.
"""
import datetime
import re
import tempfile
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

import certifi
import requests

from .models import TasaCambio

URL = 'https://www.bcv.org.ve/'
TIMEOUT = 20
CUATRO = Decimal('0.0001')
INTERMEDIO = Path(__file__).parent / 'certificados' / 'sectigo-public-server-authentication-ca-ov-r36.pem'
_IDS = {TasaCambio.Fuente.BCV_USD: 'dolar', TasaCambio.Fuente.BCV_EUR: 'euro'}
_paquete = None


class FormatoBcvError(Exception):
    """La portada del BCV no trae el recuadro esperado (cambió el diseño o está en mantenimiento)."""


def _paquete_certificados():
    """Ruta a un archivo con las autoridades de certifi más el intermedio del BCV (se arma una vez por proceso)."""
    global _paquete
    if _paquete is None or not Path(_paquete).is_file():
        contenido = Path(certifi.where()).read_text(encoding='utf-8') + '\n' + INTERMEDIO.read_text(encoding='utf-8')
        archivo = tempfile.NamedTemporaryFile('w', suffix='.pem', prefix='bcv-ca-', delete=False, encoding='utf-8')
        with archivo:
            archivo.write(contenido)
        _paquete = archivo.name
    return _paquete


def _numero(texto):
    try:
        valor = Decimal(texto.strip().replace('.', '').replace(',', '.')).quantize(CUATRO, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise FormatoBcvError(f'Valor no numérico en la portada del BCV: {texto!r}')
    if valor <= 0:
        raise FormatoBcvError('El BCV publicó una tasa en cero.')
    return valor


def leer_portada(html):
    """{fuente: (valor 4 decimales, fecha valor)} para dólar y euro. Lanza FormatoBcvError si falta algo."""
    fecha = re.search(r'Fecha Valor:\s*<span[^>]*content="(\d{4}-\d{2}-\d{2})', html)
    if not fecha:
        raise FormatoBcvError('No se encontró la «Fecha Valor» en la portada del BCV.')
    fecha = datetime.date.fromisoformat(fecha.group(1))
    datos = {}
    for fuente, ident in _IDS.items():
        bloque = re.search(rf'<div id="{ident}"[^>]*>.*?<strong[^>]*>\s*([\d.,]+)\s*</strong>', html, re.S)
        if not bloque:
            raise FormatoBcvError(f'No se encontró la tasa «{ident}» en la portada del BCV.')
        datos[fuente] = (_numero(bloque.group(1)), fecha)
    return datos


def consultar():
    """Descarga la portada del BCV (con verificación de certificado) y devuelve leer_portada(...)."""
    respuesta = requests.get(URL, timeout=TIMEOUT, verify=_paquete_certificados(),
                             headers={'User-Agent': 'Mozilla/5.0 (tasa-facturas)'})
    respuesta.raise_for_status()
    return leer_portada(respuesta.text)
