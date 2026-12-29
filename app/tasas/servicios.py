"""Tasa de cambio: lectura directa de bcv.org.ve (respaldo ve.dolarapi.com), tasa propia, fuente activa y tasa vigente.

La fuente activa vive en Configuracion `fuente_tasa` (bcv_usd | bcv_eur | propia).
"""
import logging
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import requests
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from bitacora.models import Bitacora
from bitacora.servicios import ReglaNegocioError, instantanea, registrar
from catalogos.models import Configuracion

from . import bcv
from .models import TasaCambio

logger = logging.getLogger(__name__)

TIMEOUT_API = 10
CUATRO = Decimal('0.0001')


class SinTasaError(ReglaNegocioError):
    """No hay tasa registrada para la fuente activa."""


def _valor(texto, nombre='la tasa'):
    try:
        numero = Decimal(str(texto).strip().replace(',', '.')).quantize(CUATRO, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ReglaNegocioError(f'Escriba {nombre} como número, por ejemplo 245,60.')
    if numero <= 0:
        raise ReglaNegocioError('La tasa debe ser mayor que cero.')
    if numero >= Decimal('1e9'):
        raise ReglaNegocioError('La tasa es demasiado grande.')
    return numero


def fuente_activa():
    fuente = Configuracion.obtener('fuente_tasa', TasaCambio.Fuente.BCV_USD)
    return fuente if fuente in TasaCambio.Fuente.values else TasaCambio.Fuente.BCV_USD


def tasa_vigente():
    """La tasa a usar: la más reciente de la fuente activa. Lanza SinTasaError si no hay."""
    fuente = fuente_activa()
    tasa = TasaCambio.objects.filter(fuente=fuente).order_by('-consultada', '-id').first()
    if tasa is None:
        raise SinTasaError(f'No hay una tasa registrada para «{TasaCambio.Fuente(fuente).label}». '
                           'Actualice la tasa o cambie la fuente.')
    return tasa


def tasa_para_fecha(fecha):
    """La tasa de la fuente activa más reciente cuya fecha sea <= `fecha` (o None). Para facturas y abonos de fechas pasadas."""
    return (TasaCambio.objects.filter(fuente=fuente_activa(), fecha__lte=fecha).order_by('-fecha', '-consultada', '-id').first())


def valor_escrito(texto):
    """La «Tasa BCV de ese día» escrita a mano: número > 0 con 4 decimales."""
    return _valor(texto)


def _url(fuente):
    return settings.TASA_API_URL if fuente == TasaCambio.Fuente.BCV_USD else settings.TASA_API_EUR_URL


def consultar_api(fuente):
    """Pide el valor oficial a ve.dolarapi.com (campo `promedio`). Devuelve (valor, fecha_local)."""
    respuesta = requests.get(_url(fuente), timeout=TIMEOUT_API)
    respuesta.raise_for_status()
    datos = respuesta.json()
    valor = _valor(datos['promedio'])
    fecha = timezone.localdate()
    texto = datos.get('fechaActualizacion')
    if texto:
        try:
            from django.utils.dateparse import parse_datetime
            momento = parse_datetime(texto)
            if momento:
                fecha = timezone.localtime(momento).date() if timezone.is_aware(momento) else momento.date()
        except (ValueError, TypeError):
            pass
    return valor, fecha


def actualizar_tasas_desde_api():
    """Consulta dólar y euro (directo en bcv.org.ve; si falla, en DolarApi) y guarda la tasa. Nunca lanza por fallas de red o de formato.

    Si el valor no cambió respecto a la última de esa fuente, solo se refresca `consultada`.
    Devuelve {fuente: 'guardada' | 'sin_cambios' | 'error'}.
    """
    resultado = {}
    try:
        del_bcv = bcv.consultar()
    except Exception:
        logger.warning('No se pudo leer la tasa en bcv.org.ve; se usa DolarApi de respaldo', exc_info=True)
        del_bcv = {}
    for fuente in (TasaCambio.Fuente.BCV_USD, TasaCambio.Fuente.BCV_EUR):
        try:
            valor, fecha = del_bcv[fuente] if fuente in del_bcv else consultar_api(fuente)
        except Exception:
            logger.exception('No se pudo actualizar la tasa %s', fuente)
            resultado[fuente] = 'error'
            continue
        ahora = timezone.now()
        ultima = TasaCambio.objects.filter(fuente=fuente).order_by('-consultada', '-id').first()
        if ultima is not None and ultima.valor == valor:
            ultima.consultada = ahora
            ultima.save(update_fields=['consultada'])
            resultado[fuente] = 'sin_cambios'
        else:
            TasaCambio.objects.create(fuente=fuente, valor=valor, fecha=fecha, consultada=ahora)
            resultado[fuente] = 'guardada'
    return resultado


def _exigir(usuario, permiso):
    if not getattr(usuario, 'is_authenticated', False) or not usuario.has_perm(permiso):
        raise PermissionDenied('No tiene permiso para realizar esta acción.')


def registrar_tasa_propia(usuario, valor):
    """Registra una tasa manual. Permiso `tasas.registrar_tasa_propia`; queda en bitácora."""
    _exigir(usuario, 'tasas.registrar_tasa_propia')
    numero = _valor(valor)
    ahora = timezone.now()
    with transaction.atomic():
        tasa = TasaCambio.objects.create(fuente=TasaCambio.Fuente.PROPIA, valor=numero,
                                         fecha=timezone.localdate(ahora), consultada=ahora, registrada_por=usuario)
        registrar(usuario, Bitacora.Accion.CREAR, tasa, None, instantanea(tasa))
    return tasa


def cambiar_fuente(usuario, fuente):
    """Cambia Configuracion.fuente_tasa. Permiso `tasas.cambiar_fuente_tasa`; queda en bitácora."""
    _exigir(usuario, 'tasas.cambiar_fuente_tasa')
    if fuente not in TasaCambio.Fuente.values:
        raise ReglaNegocioError('Fuente de tasa no válida.')
    with transaction.atomic():
        conf, _ = Configuracion.objects.select_for_update().get_or_create(clave='fuente_tasa', defaults={'valor': fuente})
        if conf.valor == fuente:
            return conf
        antes = instantanea(conf)
        conf.valor = fuente
        conf.save(update_fields=['valor'])
        registrar(usuario, Bitacora.Accion.EDITAR, conf, antes, instantanea(conf))
    return conf
