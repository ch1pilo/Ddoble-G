from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from bitacora.servicios import ReglaNegocioError
from nucleo.permisos import permiso_requerido

from . import servicios
from .models import TasaCambio


@permiso_requerido('tasas.view_tasacambio')
def tasa(request):
    try:
        vigente = servicios.tasa_vigente()
    except servicios.SinTasaError:
        vigente = None
    return render(request, 'tasas/tasa.html', {
        'seccion': 'tasa', 'vigente': vigente, 'fuente': servicios.fuente_activa(),
        'fuentes': TasaCambio.Fuente.choices, 'historial': TasaCambio.objects.select_related('registrada_por')[:15],
        'puede_actualizar': request.user.has_perm('tasas.actualizar_tasa'),
        'puede_propia': request.user.has_perm('tasas.registrar_tasa_propia'),
        'puede_fuente': request.user.has_perm('tasas.cambiar_fuente_tasa'),
    })


@require_POST
@permiso_requerido('tasas.actualizar_tasa')
def actualizar(request):
    resultado = servicios.actualizar_tasas_desde_api()
    if 'error' in resultado.values():
        messages.error(request, 'No se pudo consultar ve.dolarapi.com ahora. Se mantiene la última tasa.')
    else:
        messages.success(request, 'Tasa BCV actualizada.')
    return redirect('tasas:tasa')


@require_POST
@permiso_requerido('tasas.cambiar_fuente_tasa')
def fuente(request):
    try:
        servicios.cambiar_fuente(request.user, request.POST.get('fuente', ''))
        messages.success(request, 'Fuente de la tasa cambiada.')
    except ReglaNegocioError as error:
        messages.error(request, str(error))
    return redirect('tasas:tasa')


@require_POST
@permiso_requerido('tasas.registrar_tasa_propia')
def propia(request):
    try:
        t = servicios.registrar_tasa_propia(request.user, request.POST.get('valor', ''))
        messages.success(request, f'Tasa propia registrada: {t.valor} Bs por $.')
    except ReglaNegocioError as error:
        messages.error(request, str(error))
    return redirect('tasas:tasa')
