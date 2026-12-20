import datetime

from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Q, TextField
from django.db.models.functions import Cast
from django.shortcuts import render
from django.views.decorators.http import require_GET

from nucleo.permisos import permiso_requerido

from . import lectura
from .models import Bitacora

POR_PAGINA = 60


def _fecha(texto):
    try:
        return datetime.date.fromisoformat(texto)
    except (TypeError, ValueError):
        return None


@require_GET
@permiso_requerido('bitacora.view_bitacora')
def lista(request):
    """Bitácora de solo lectura: filtros por usuario, módulo, fechas y texto; agrupada por día."""
    p = request.GET
    qs = Bitacora.objects.select_related('usuario')
    filtros = {'usuario': p.get('usuario', ''), 'modulo': p.get('modulo', ''), 'desde': p.get('desde', ''), 'hasta': p.get('hasta', ''),
               'q': (p.get('q') or '').strip()}
    if filtros['usuario'].isdigit():
        qs = qs.filter(usuario_id=int(filtros['usuario']))
    else:
        filtros['usuario'] = ''
    if filtros['modulo'] in lectura.MODULOS:
        qs = qs.filter(tabla__in=lectura.MODULOS[filtros['modulo']])
    else:
        filtros['modulo'] = ''
    desde, hasta = _fecha(filtros['desde']), _fecha(filtros['hasta'])
    if desde:
        qs = qs.filter(fecha__date__gte=desde)
    else:
        filtros['desde'] = ''
    if hasta:
        qs = qs.filter(fecha__date__lte=hasta)
    else:
        filtros['hasta'] = ''
    if filtros['q']:
        qs = qs.annotate(_antes=Cast('antes', TextField()), _despues=Cast('despues', TextField()))
        for termino in filtros['q'].split():
            qs = qs.filter(Q(motivo__icontains=termino) | Q(usuario__username__icontains=termino) | Q(usuario__first_name__icontains=termino)
                           | Q(usuario__last_name__icontains=termino) | Q(_antes__icontains=termino) | Q(_despues__icontains=termino))
    paginador = Paginator(qs.order_by('-fecha', '-id'), POR_PAGINA)
    pagina = paginador.get_page(p.get('pagina'))
    grupos = lectura.agrupar_por_dia(lectura.describir(pagina.object_list))
    resto = {k: v for k, v in filtros.items() if v}
    from urllib.parse import urlencode
    return render(request, 'ajustes/bitacora.html', {
        'seccion': 'ajustes', 'grupos': grupos, 'pagina': pagina, 'filtros': filtros, 'total': paginador.count,
        'usuarios': User.objects.filter(pk__in=Bitacora.objects.values('usuario_id')).order_by('first_name', 'username'),
        'modulos': list(lectura.MODULOS), 'query_base': urlencode(resto), 'hay_filtros': bool(resto)})
