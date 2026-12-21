import json
import re

from django.contrib import messages
from django.db.models import Count, Q, Sum, Value
from django.db.models.functions import Concat
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from bitacora import servicios as bit
from catalogos.models import PrefijoTelefono, Zona
from facturas import consultas
from facturas.models import Factura
from nucleo.permisos import permiso_requerido

from .forms import ClienteForm, FiltroClientesForm
from .models import Cliente


def _es_htmx(request):
    return request.headers.get('HX-Request') == 'true'


def _consulta(params):
    filtro = FiltroClientesForm(params)
    filtro.is_valid()
    datos = filtro.cleaned_data
    qs = Cliente.objects.select_related('zona', 'prefijo_telefono__pais').annotate(
        tel_plano=Concat('prefijo_telefono__codigo', 'numero'))
    estado = datos.get('estado') or 'activos'
    if estado == 'activos':
        qs = qs.filter(activo=True)
    elif estado == 'inactivos':
        qs = qs.filter(activo=False)
    if datos.get('zona'):
        qs = qs.filter(zona=datos['zona'])
    for termino in (datos.get('q') or '').split():
        digitos = re.sub(r'\D', '', termino)
        cond = Q(nombre__icontains=termino) | Q(apellido__icontains=termino)
        if digitos:
            cond |= Q(tel_plano__contains=digitos) | Q(numero__contains=digitos)
        qs = qs.filter(cond)
    vigentes = Q(facturas__tipo='factura', facturas__anulada=False)
    qs = qs.annotate(compras=Count('facturas', filter=vigentes), debe=Sum('facturas__saldo', filter=vigentes & Q(facturas__saldo__gt=0)))
    return qs, estado, datos


@permiso_requerido('clientes.view_cliente')
def lista(request):
    qs, estado, datos = _consulta(request.GET)
    contexto = {'seccion': 'clientes', 'clientes': qs, 'zonas': Zona.objects.all(), 'estado': estado,
                'q': datos.get('q') or '', 'zona_sel': datos['zona'].pk if datos.get('zona') else None}
    if _es_htmx(request) and request.headers.get('HX-Target') == 'filas':
        return render(request, 'clientes/_filas.html', contexto)
    return render(request, 'clientes/lista.html', contexto)


@permiso_requerido('clientes.view_cliente')
def ficha(request, pk):
    cliente = get_object_or_404(Cliente.objects.select_related('zona', 'prefijo_telefono__pais'), pk=pk)
    tasa = consultas.tasa_hoy()
    qs, filtros = consultas.filtrar(request.GET, base=Factura.objects.filter(cliente=cliente))
    facturas = consultas.anotar(list(qs), tasa)
    contexto = {'seccion': 'clientes', 'cliente': cliente, 'resumen': consultas.resumen_cliente(cliente, tasa), 'facturas': facturas,
                'filtros': filtros, 'tasa': tasa, **consultas.opciones_filtros()}
    if request.headers.get('HX-Request') == 'true' and request.headers.get('HX-Target') == 'facturas-cliente':
        return render(request, 'clientes/_facturas.html', contexto)
    return render(request, 'clientes/ficha.html', contexto)


def _formulario(request, cliente=None):
    form = ClienteForm(request.POST or None, instance=cliente)
    if request.method == 'POST' and form.is_valid():
        nuevo = cliente is None
        obj = bit.guardar_formulario(request.user, form)
        messages.success(request, f'Se {"creó" if nuevo else "guardó"} el cliente {obj}.')
        destino = reverse('clientes:ficha', args=[obj.pk])
        if _es_htmx(request):
            respuesta = HttpResponse(status=204)
            respuesta['HX-Redirect'] = destino
            return respuesta
        return redirect(destino)
    modal = _es_htmx(request)
    contexto = {'seccion': 'clientes', 'form': form, 'cliente': cliente, 'modal': modal}
    return render(request, 'clientes/_form.html' if modal else 'clientes/form.html', contexto)


@permiso_requerido('clientes.add_cliente')
def nuevo(request):
    return _formulario(request)


@permiso_requerido('clientes.add_cliente')
def nuevo_desde_factura(request):
    """El mismo formulario de nuevo cliente, en modal, dentro de Nueva factura. Al guardar avisa (HX-Trigger) para que
    la factura elija al cliente creado sin recargar la página."""
    form = ClienteForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        obj = bit.guardar_formulario(request.user, form)
        respuesta = HttpResponse(status=200)
        respuesta['HX-Reswap'] = 'none'
        respuesta['HX-Trigger'] = json.dumps({'cliente-creado': {'id': obj.pk}})
        return respuesta
    existente = None
    if form.errors.get('numero') and form.data.get('prefijo_telefono'):
        existente = Cliente.objects.filter(prefijo_telefono_id=form.data['prefijo_telefono'], activo=True,
                                           numero=re.sub(r'[\s\-]', '', form.data.get('numero', ''))).first()
    return render(request, 'clientes/_form.html', {'form': form, 'cliente': None, 'modal': True, 'centrado': True, 'existente': existente})


@permiso_requerido('clientes.change_cliente')
def editar(request, pk):
    return _formulario(request, get_object_or_404(Cliente, pk=pk))


@require_POST
@permiso_requerido('clientes.desactivar_cliente')
def desactivar(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk)
    try:
        bit.desactivar(request.user, cliente, request.POST.get('motivo'))
        messages.success(request, f'Se desactivó a {cliente}.')
    except bit.ReglaNegocioError as error:
        messages.error(request, str(error))
    return redirect('clientes:ficha', pk=pk)


@require_POST
@permiso_requerido('clientes.desactivar_cliente')
def activar(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk)
    bit.activar(request.user, cliente)
    messages.success(request, f'Se reactivó a {cliente}.')
    return redirect('clientes:ficha', pk=pk)


# --- Fragmentos HTMX del formulario ---
@require_GET
@permiso_requerido('clientes.view_cliente')
def prefijos(request):
    pais = request.GET.get('pais') or 0
    opciones = PrefijoTelefono.objects.filter(pais_id=pais if str(pais).isdigit() else 0, activo=True)
    return render(request, 'clientes/_opciones_prefijo.html', {'prefijos': opciones})


@require_GET
@permiso_requerido('clientes.view_cliente')
def vista_previa(request):
    prefijo = PrefijoTelefono.objects.select_related('pais').filter(
        pk=request.GET.get('prefijo_telefono') if str(request.GET.get('prefijo_telefono', '')).isdigit() else 0).first()
    numero = re.sub(r'\D', '', request.GET.get('numero', ''))[:7]
    if prefijo:
        texto = f'{prefijo.pais.codigo} {prefijo.codigo}-{numero}{"x" * (7 - len(numero))}'
    else:
        texto = None
    return render(request, 'clientes/_vista_previa.html', {'texto': texto})


@require_GET
@permiso_requerido('clientes.view_cliente')
def zona_modalidad(request):
    zid = request.GET.get('zona', '')
    zona = Zona.objects.filter(pk=zid).first() if str(zid).isdigit() else None
    return render(request, 'clientes/_zona_modalidad.html', {'zona': zona})
