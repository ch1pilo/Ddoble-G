"""Estados del pedido: crear, renombrar, reordenar con flechas, desactivar con motivo. Reglas en el backend, con bitácora."""
from django.db import transaction
from django.db.models import Max

from bitacora import servicios as bit
from bitacora.models import Bitacora

from .models import EstadoPedido


def _validar_nombre(nombre, excluir_pk=None):
    nombre = (nombre or '').strip()
    if not nombre:
        raise bit.ReglaNegocioError('Escriba el nombre del estado.')
    if len(nombre) > 80:
        raise bit.ReglaNegocioError('El nombre es demasiado largo.')
    if EstadoPedido.objects.filter(nombre__iexact=nombre).exclude(pk=excluir_pk).exists():
        raise bit.ReglaNegocioError('Ya existe un estado con ese nombre.')
    return nombre


def crear(usuario, nombre, es_final=False, cuenta_dias_guardado=False):
    nombre = _validar_nombre(nombre)
    with transaction.atomic():
        orden = (EstadoPedido.objects.aggregate(m=Max('orden'))['m'] or 0) + 1
        estado = EstadoPedido.objects.create(nombre=nombre, es_final=bool(es_final),
                                             cuenta_dias_guardado=bool(cuenta_dias_guardado) and not bool(es_final), orden=orden)
        bit.registrar(usuario, Bitacora.Accion.CREAR, estado, None, bit.instantanea(estado))
    return estado


def editar(usuario, estado, nombre, es_final, cuenta_dias_guardado=False):
    nombre = _validar_nombre(nombre, excluir_pk=estado.pk)
    with transaction.atomic():
        antes = bit.instantanea(estado)
        estado.nombre, estado.es_final = nombre, bool(es_final)
        estado.cuenta_dias_guardado = bool(cuenta_dias_guardado) and not estado.es_final
        estado.save(update_fields=['nombre', 'es_final', 'cuenta_dias_guardado'])
        bit.registrar(usuario, Bitacora.Accion.EDITAR, estado, antes, bit.instantanea(estado))
    return estado


def mover(usuario, estado, direccion):
    """Intercambia el lugar con el vecino (arriba/abajo) y deja los órdenes como 1..n."""
    with transaction.atomic():
        lista = list(EstadoPedido.objects.select_for_update().order_by('orden', 'id'))
        i = next(k for k, e in enumerate(lista) if e.pk == estado.pk)
        j = i - 1 if direccion == 'arriba' else i + 1
        if j < 0 or j >= len(lista):
            return estado
        lista[i], lista[j] = lista[j], lista[i]
        for pos, e in enumerate(lista, start=1):
            if e.orden != pos:
                antes = bit.instantanea(e)
                e.orden = pos
                e.save(update_fields=['orden'])
                if e.pk == estado.pk:
                    bit.registrar(usuario, Bitacora.Accion.EDITAR, e, antes, bit.instantanea(e))
        estado.refresh_from_db()
    return estado


def desactivar(usuario, estado, motivo):
    bit.exigir_motivo(motivo)
    if estado.activo and not EstadoPedido.objects.filter(activo=True).exclude(pk=estado.pk).exists():
        raise bit.ReglaNegocioError('Debe quedar al menos un estado activo.')
    return bit.desactivar(usuario, estado, motivo)


def activar(usuario, estado):
    return bit.activar(usuario, estado)
