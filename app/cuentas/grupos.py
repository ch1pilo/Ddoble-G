"""Servicio de grupos: crear, editar, desactivar y activar con bitácora. Las reglas viven aquí (backend)."""
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.db import transaction

from bitacora import servicios as bit
from bitacora.models import Bitacora

from .catalogo_permisos import TODOS, permisos_existentes
from .models import EstadoGrupo

PERMISO = 'cuentas.gestionar_grupos'


def _exigir(usuario):
    if not getattr(usuario, 'is_authenticated', False) or not usuario.has_perm(PERMISO):
        raise PermissionDenied('No tiene permiso para gestionar grupos.')


def esta_activo(grupo):
    return not EstadoGrupo.objects.filter(grupo=grupo, activo=False).exists()


def foto(grupo):
    estado = EstadoGrupo.objects.filter(grupo=grupo).first()
    return {'id': grupo.pk, 'nombre': grupo.name, 'activo': estado is None or estado.activo,
            'permisos': sorted(f'{p.content_type.app_label}.{p.codename}' for p in grupo.permissions.select_related('content_type'))}


def _validar(nombre, codigos, excluir_pk=None):
    nombre = (nombre or '').strip()
    if not nombre:
        raise bit.ReglaNegocioError('Escriba el nombre del grupo.')
    if len(nombre) > 150:
        raise bit.ReglaNegocioError('El nombre es demasiado largo.')
    if Group.objects.filter(name__iexact=nombre).exclude(pk=excluir_pk).exists():
        raise bit.ReglaNegocioError('Ya existe un grupo con ese nombre.')
    codigos = set(codigos or [])
    invalidos = codigos - set(TODOS)
    if invalidos:
        raise bit.ReglaNegocioError('Hay permisos que no se pueden asignar.')
    disponibles = permisos_existentes()
    return nombre, [disponibles[c] for c in TODOS if c in codigos and c in disponibles]


def crear_grupo(usuario, nombre, codigos):
    _exigir(usuario)
    nombre, permisos = _validar(nombre, codigos)
    with transaction.atomic():
        grupo = Group.objects.create(name=nombre)
        grupo.permissions.set(permisos)
        bit.registrar(usuario, Bitacora.Accion.CREAR, grupo, None, foto(grupo))
    return grupo


def editar_grupo(usuario, grupo, nombre, codigos):
    _exigir(usuario)
    nombre, permisos = _validar(nombre, codigos, excluir_pk=grupo.pk)
    with transaction.atomic():
        antes = foto(grupo)
        grupo.name = nombre
        grupo.save(update_fields=['name'])
        grupo.permissions.set(permisos)
        bit.registrar(usuario, Bitacora.Accion.EDITAR, grupo, antes, foto(grupo))
    return grupo


def desactivar_grupo(usuario, grupo, motivo):
    _exigir(usuario)
    motivo = bit.exigir_motivo(motivo)
    if not usuario.is_superuser and usuario.groups.filter(pk=grupo.pk).exists():
        raise bit.ReglaNegocioError('No puede desactivar un grupo al que usted pertenece.')
    with transaction.atomic():
        antes = foto(grupo)
        EstadoGrupo.objects.update_or_create(grupo=grupo, defaults={'activo': False, 'motivo_desactivacion': motivo[:255]})
        bit.registrar(usuario, Bitacora.Accion.DESACTIVAR, grupo, antes, foto(grupo), motivo)
    return grupo


def activar_grupo(usuario, grupo):
    _exigir(usuario)
    with transaction.atomic():
        antes = foto(grupo)
        EstadoGrupo.objects.update_or_create(grupo=grupo, defaults={'activo': True, 'motivo_desactivacion': ''})
        bit.registrar(usuario, Bitacora.Accion.ACTIVAR, grupo, antes, foto(grupo))
    return grupo
