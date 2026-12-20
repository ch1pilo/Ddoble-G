"""Escritura con bitácora: crear, editar, desactivar y activar. Nada se borra.

Todas las vistas pasan por aquí, así la regla («desactivar exige motivo», «todo cambio queda
en la bitácora») vive en el backend y no depende del HTML.
"""
import datetime
from decimal import Decimal

from django.db import transaction
from django.db.models import Model

from .models import Bitacora


class ReglaNegocioError(Exception):
    """Se rompió una regla de negocio; el mensaje está en español y se puede mostrar."""


def a_json(valor):
    if valor is None or isinstance(valor, (bool, int, str)):
        return valor
    if isinstance(valor, (float, Decimal)):
        return str(valor)
    if isinstance(valor, (datetime.datetime, datetime.date, datetime.time)):
        return valor.isoformat()
    if isinstance(valor, Model):
        return valor.pk
    return str(valor)


def instantanea(obj):
    """Foto JSON de los campos del objeto (sin contraseñas)."""
    return {c.attname: a_json(getattr(obj, c.attname)) for c in obj._meta.concrete_fields if c.name != 'password'}


def registrar(usuario, accion, obj, antes=None, despues=None, motivo=''):
    return Bitacora.objects.create(
        usuario=usuario if getattr(usuario, 'pk', None) else None,
        accion=accion, tabla=obj._meta.db_table, registro_id=obj.pk,
        antes=antes, despues=despues, motivo=(motivo or '')[:255])


def guardar_formulario(usuario, form):
    """Guarda un ModelForm ya válido y deja la bitácora (crear o editar)."""
    with transaction.atomic():
        nuevo = form.instance.pk is None
        antes = None if nuevo else instantanea(type(form.instance).objects.get(pk=form.instance.pk))
        obj = form.save()
        registrar(usuario, Bitacora.Accion.CREAR if nuevo else Bitacora.Accion.EDITAR,
                  obj, antes, instantanea(obj))
    return obj


def exigir_motivo(motivo):
    motivo = (motivo or '').strip()
    if not motivo:
        raise ReglaNegocioError('Debe escribir el motivo para desactivar.')
    return motivo


def desactivar(usuario, obj, motivo):
    """Desactiva (activo=False) exigiendo motivo. Nunca borra."""
    motivo = exigir_motivo(motivo)
    with transaction.atomic():
        antes = instantanea(obj)
        obj.activo = False
        campos = ['activo']
        if hasattr(obj, 'motivo_desactivacion'):
            obj.motivo_desactivacion = motivo[:255]
            campos.append('motivo_desactivacion')
        obj.save(update_fields=campos)
        registrar(usuario, Bitacora.Accion.DESACTIVAR, obj, antes, instantanea(obj), motivo)
    return obj


def activar(usuario, obj):
    with transaction.atomic():
        antes = instantanea(obj)
        obj.activo = True
        campos = ['activo']
        if hasattr(obj, 'motivo_desactivacion'):
            obj.motivo_desactivacion = ''
            campos.append('motivo_desactivacion')
        obj.save(update_fields=campos)
        registrar(usuario, Bitacora.Accion.ACTIVAR, obj, antes, instantanea(obj))
    return obj
