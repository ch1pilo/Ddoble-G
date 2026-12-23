from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from bitacora.servicios import ReglaNegocioError
from nucleo.permisos import permiso_requerido

from . import estados as srv
from .models import EstadoPedido

AJUSTES = 'catalogos.gestionar_ajustes'


@permiso_requerido(AJUSTES)
def estados(request):
    return render(request, 'ajustes/estados.html', {'seccion': 'ajustes', 'estados': EstadoPedido.objects.order_by('orden', 'id')})


def _ejecutar(request, accion, mensaje):
    try:
        resultado = accion()
        if mensaje:
            messages.success(request, mensaje)
        return resultado
    except ReglaNegocioError as e:
        messages.error(request, str(e))
    return redirect('ajustes:estados')


@require_POST
@permiso_requerido(AJUSTES)
def nuevo(request):
    _ejecutar(request, lambda: srv.crear(request.user, request.POST.get('nombre'), request.POST.get('es_final') == 'on',
                                         request.POST.get('cuenta_dias_guardado') == 'on'), 'Estado guardado.')
    return redirect('ajustes:estados')


@require_POST
@permiso_requerido(AJUSTES)
def editar(request, pk):
    estado = get_object_or_404(EstadoPedido, pk=pk)
    _ejecutar(request, lambda: srv.editar(request.user, estado, request.POST.get('nombre'), request.POST.get('es_final') == 'on',
                                          request.POST.get('cuenta_dias_guardado') == 'on'), 'Cambios guardados.')
    return redirect('ajustes:estados')


@require_POST
@permiso_requerido(AJUSTES)
def mover(request, pk, direccion):
    if direccion not in ('arriba', 'abajo'):
        raise Http404('Dirección desconocida.')
    srv.mover(request.user, get_object_or_404(EstadoPedido, pk=pk), direccion)
    return redirect('ajustes:estados')


@require_POST
@permiso_requerido(AJUSTES)
def desactivar(request, pk):
    estado = get_object_or_404(EstadoPedido, pk=pk)
    _ejecutar(request, lambda: srv.desactivar(request.user, estado, request.POST.get('motivo')), f'Se desactivó: {estado}.')
    return redirect('ajustes:estados')


@require_POST
@permiso_requerido(AJUSTES)
def activar(request, pk):
    estado = get_object_or_404(EstadoPedido, pk=pk)
    srv.activar(request.user, estado)
    messages.success(request, f'Se activó: {estado}.')
    return redirect('ajustes:estados')
