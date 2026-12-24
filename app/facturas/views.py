from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q, Value
from django.db.models.functions import Concat
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from bitacora.servicios import ReglaNegocioError
from catalogos.models import Categoria, EstadoPedido
from catalogos.tienda import fecha_corte_numeracion
from clientes.models import Cliente
from nucleo.permisos import permiso_requerido
from tasas.servicios import tasa_para_fecha

from . import consultas, forms, servicios
from .models import Factura

LINEA_VACIA = {'descripcion': '', 'cantidad': '1', 'precio': ''}


def contexto_manual(codigo='', fecha='', tasa='', proponer=False):
    """Campos de la numeración manual. Solo aplican mientras hoy sea anterior a la fecha de corte.

    Con `proponer` (o si la tasa está vacía) se rellena la tasa registrada más reciente hasta la fecha elegida.
    """
    corte, hoy = fecha_corte_numeracion(), servicios.hoy()
    propuesta, error = None, ''
    try:
        dia = forms.fecha_iso(fecha)
    except ReglaNegocioError as e:
        dia, error = None, str(e)
    if dia is not None:
        propuesta = tasa_para_fecha(dia)
        if proponer or not (tasa or '').strip():
            tasa = forms.tasa_texto(propuesta.valor) if propuesta else ''
    return {'activo': hoy < corte, 'corte': corte, 'max_fecha': min(hoy, corte - timedelta(days=1)), 'codigo': codigo,
            'fecha': fecha, 'tasa': tasa, 'propuesta': propuesta, 'sin_tasa': dia is not None and propuesta is None, 'error': error}


def _puede_escribir(request):
    u = request.user
    if not u.is_authenticated:
        from django.contrib.auth.views import redirect_to_login
        return redirect_to_login(request.get_full_path())
    if not (u.is_active and (u.has_perm('facturas.add_factura') or u.has_perm('facturas.change_factura'))):
        raise PermissionDenied('No tiene permiso para esta pantalla.')
    return None


# --- Lista -----------------------------------------------------------------------------------
@permiso_requerido('facturas.view_factura')
def lista(request):
    qs, filtros = consultas.filtrar(request.GET, ocultar_archivadas=True, usuario=request.user)
    tasa = consultas.tasa_hoy()
    facturas = consultas.anotar(list(qs), tasa)
    puede_ver_por_cobrar = request.user.has_perm('facturas.ver_total_por_cobrar')
    contexto = {'seccion': 'facturas', 'filtros': filtros, 'grupos': consultas.agrupar_por_mes(facturas), 'total': len(facturas),
                'puede_ver_por_cobrar': puede_ver_por_cobrar,
                'por_cobrar': consultas.por_cobrar(tasa=tasa) if puede_ver_por_cobrar else None,
                'alertas_guardado': consultas.alertas_guardado(),
                'archivadas_total': Factura.objects.filter(tipo=Factura.Tipo.FACTURA, archivada=True).count(),
                'tasa': tasa, **consultas.opciones_filtros()}
    if request.headers.get('HX-Request') == 'true' and request.headers.get('HX-Target') == 'resultado':
        return render(request, 'facturas/_resultado.html', contexto)
    return render(request, 'facturas/lista.html', contexto)


# --- Formulario (nueva / editar) ----------------------------------------------------------------
def _contexto_form(raw, factura=None, errores=None, usuario=None):
    tiendas = list(Categoria.objects.filter(activo=True).order_by('id'))
    cliente = Cliente.objects.select_related('prefijo_telefono__pais', 'zona').filter(pk=raw['cliente']).first() if raw['cliente'] else None
    categoria = next((c for c in tiendas if c.pk == raw['categoria']), None)
    if factura is not None:
        categoria = factura.categoria
        if categoria not in tiendas:
            tiendas.append(categoria)
    elif categoria is None and tiendas:
        categoria = tiendas[0]
        raw['categoria'] = categoria.pk
    puede_asignar = bool(usuario and usuario.is_authenticated and usuario.has_perm('facturas.asignar_factura'))
    vendedoras = servicios.vendedoras_elegibles(incluir=factura.asignada_a if factura else usuario) if puede_asignar else []
    return {'seccion': 'facturas', 'raw': raw, 'factura': factura, 'errores': errores or [], 'cliente': cliente, 'categoria': categoria,
            'tiendas': tiendas, 'puede_asignar': puede_asignar, 'vendedoras': vendedoras,
            **_dinamico(raw, cliente, categoria, factura), 'bloqueado': bool(factura and factura.es_emitida),
            'manual': contexto_manual(raw.get('codigo_manual', ''), raw.get('fecha_factura', ''), raw.get('tasa_manual', ''))}


def _dinamico(raw, cliente, categoria, factura=None):
    # una factura emitida se muestra con la tasa guardada al emitirla; lo demás, con la de hoy
    tasa = factura.tasa if factura is not None and factura.es_emitida and factura.tasa_id else consultas.tasa_hoy()
    previa = forms.vista_previa(raw)
    return {'previa': previa, 'tasa': tasa, 'total_bs': servicios.total_en_bs(previa['total'], tasa.valor) if tasa else None,
            'subtotal_bs': servicios.total_en_bs(previa['subtotal'], tasa.valor) if tasa else None,
            'aviso': servicios.aviso_descuento(cliente, categoria),
            'proximo': categoria.proximo_codigo(servicios.hoy().year) if categoria and servicios.hoy() >= fecha_corte_numeracion() else '',
            'lineas': list(zip(raw['lineas'], previa['subtotales']))}


@permiso_requerido('facturas.add_factura')
def nueva(request):
    return _formulario(request, None)


@permiso_requerido('facturas.view_factura')
def editar(request, pk):
    factura = get_object_or_404(Factura.objects.select_related('cliente', 'categoria'), pk=pk)
    if factura.anulada:
        messages.error(request, 'Una factura anulada no se puede editar.')
        return redirect('facturas:detalle', pk=pk)
    permiso = 'facturas.add_factura' if factura.es_borrador else 'facturas.change_factura'
    if not request.user.has_perm(permiso):
        raise PermissionDenied('No tiene permiso para esta pantalla.')
    return _formulario(request, factura)


def _formulario(request, factura):
    errores = []
    if request.method == 'POST':
        raw = forms.leer_post(request.POST)
        try:
            with transaction.atomic():
                datos = forms.a_datos(raw)
                if factura is None:
                    factura = servicios.crear_borrador(request.user, datos)
                    creada = True
                else:
                    factura = servicios.editar(request.user, factura, datos)
                    creada = False
                if request.POST.get('accion') == 'convertir':
                    factura = servicios.convertir(request.user, factura,
                                                  forms.a_manual(raw['codigo_manual'], raw['fecha_factura'], raw['tasa_manual']))
                    messages.success(request, f'Factura {factura.codigo} emitida.')
                else:
                    messages.success(request, 'Borrador guardado.' if factura.es_borrador else f'Factura {factura.codigo} actualizada.')
            return redirect('facturas:detalle', pk=factura.pk)
        except ReglaNegocioError as e:
            errores.append(str(e))
    else:
        if factura is not None:
            raw = forms.desde_factura(factura)
        else:
            raw = {'cliente': None, 'categoria': None, 'asignada_a': request.user.pk,
                   'lineas': [dict(LINEA_VACIA)], 'descuento_tipo': Factura.DescuentoTipo.PORCENTAJE,
                   'descuento_valor': '', 'envio': ''}
            cid = request.GET.get('cliente')
            if cid and cid.isdigit() and Cliente.objects.filter(pk=cid, activo=True).exists():
                raw['cliente'] = int(cid)
    return render(request, 'facturas/form.html', _contexto_form(raw, factura, errores, usuario=request.user))


def _fragmento(request, plantilla, raw, extra=None):
    pk = request.POST.get('factura', '')
    factura = Factura.objects.select_related('categoria', 'cliente', 'asignada_a').filter(pk=pk).first() if pk.isdigit() else None
    contexto = _contexto_form(raw, factura, usuario=request.user)
    contexto.update(extra or {})
    contexto['oob'] = True
    return render(request, plantilla, contexto)


@require_POST
def recalcular(request):
    denegado = _puede_escribir(request)
    if denegado:
        return denegado
    return _fragmento(request, 'facturas/_resumen_oob.html', forms.leer_post(request.POST))


@require_POST
def agregar_linea(request):
    denegado = _puede_escribir(request)
    if denegado:
        return denegado
    raw = forms.leer_post(request.POST)
    raw['lineas'].append(dict(LINEA_VACIA))
    return _fragmento(request, 'facturas/_articulos_oob.html', raw)


@require_POST
def quitar_linea(request, indice):
    denegado = _puede_escribir(request)
    if denegado:
        return denegado
    raw = forms.leer_post(request.POST)
    if len(raw['lineas']) > 1 and 0 <= indice < len(raw['lineas']):
        del raw['lineas'][indice]
    return _fragmento(request, 'facturas/_articulos_oob.html', raw)


@require_GET
def buscar_cliente(request):
    denegado = _puede_escribir(request)
    if denegado:
        return denegado
    qs = Cliente.objects.filter(activo=True).select_related('prefijo_telefono__pais', 'zona').annotate(
        tel_plano=Concat('prefijo_telefono__codigo', 'numero'), completo=Concat('nombre', Value(' '), 'apellido'))
    texto = (request.GET.get('q_cliente') or '').strip()
    resultados = []
    if texto:
        import re
        for termino in texto.split():
            digitos = re.sub(r'\D', '', termino)
            cond = Q(completo__icontains=termino)
            if digitos:
                cond |= Q(tel_plano__contains=digitos) | Q(numero__contains=digitos)
            qs = qs.filter(cond)
        resultados = list(qs[:8])
    return render(request, 'facturas/_resultados_cliente.html', {'resultados': resultados, 'texto': texto})


@require_POST
def elegir_cliente(request):
    denegado = _puede_escribir(request)
    if denegado:
        return denegado
    raw = forms.leer_post(request.POST)
    cliente = Cliente.objects.filter(pk=raw['cliente'], activo=True).first() if raw['cliente'] else None
    raw['cliente'] = cliente.pk if cliente else None
    return _fragmento(request, 'facturas/_cliente_oob.html', raw)


@require_GET
@permiso_requerido('facturas.convertir_factura')
def manual_campos(request):
    """Campos de la numeración manual con la tasa propuesta para la fecha elegida (HTMX al cambiar la fecha)."""
    g = request.GET
    return render(request, 'facturas/_numeracion_manual.html',
                  {'manual': contexto_manual(g.get('codigo_manual', ''), g.get('fecha_factura', ''), '', proponer=True)})


# --- Detalle y acciones -----------------------------------------------------------------------
@permiso_requerido('facturas.view_factura')
def detalle(request, pk):
    factura = get_object_or_404(Factura.objects.select_related(
        'cliente__prefijo_telefono__pais', 'categoria', 'estado_pedido', 'creada_por', 'asignada_a'
    ), pk=pk)
    tasa = consultas.tasa_hoy()
    consultas.anotar([factura], tasa)
    u = request.user
    puede_asignar = not factura.anulada and u.has_perm('facturas.asignar_factura')
    contexto = {
        'seccion': 'facturas', 'f': factura, 'items': factura.items.all(), 'tasa': tasa,
        'puede_editar': not factura.anulada and u.has_perm('facturas.add_factura' if factura.es_borrador else 'facturas.change_factura'),
        'puede_convertir': factura.es_borrador and not factura.anulada and u.has_perm('facturas.convertir_factura'),
        'puede_anular': not factura.anulada and u.has_perm('facturas.add_factura' if factura.es_borrador else 'facturas.anular_factura'),
        'puede_asignar': puede_asignar,
        'vendedoras': servicios.vendedoras_elegibles(incluir=factura.asignada_a) if puede_asignar else [],
        'puede_archivar': factura.es_emitida and not factura.anulada and u.has_perm('facturas.archivar_factura'),
        'manual': contexto_manual() if factura.es_borrador else None,
        'puede_abono': factura.con_saldo and u.has_perm('facturas.registrar_abono'),
        'puede_anular_abono': factura.es_emitida and not factura.anulada and u.has_perm('facturas.anular_abono'),
        'puede_comprobante': not factura.anulada and u.has_perm('facturas.generar_comprobante'),
    }
    contexto.update(_extra_detalle(request, factura))
    return render(request, 'facturas/detalle.html', contexto)


def _extra_detalle(request, factura):
    if not factura.es_emitida:
        return {}
    u = request.user
    actual = factura.estado_pedido
    opciones = EstadoPedido.objects.filter(activo=True).exclude(pk=actual.pk if actual else None).order_by('orden', 'id')
    puede = (not factura.anulada and u.has_perm('facturas.cambiar_estado') and not (actual and actual.es_final) and opciones.exists())
    return {'historial': factura.historial.select_related('estado_nuevo', 'usuario'), 'puede_estado': puede, 'opciones_estado': opciones,
            'abonos': factura.abonos.select_related('forma_pago', 'registrado_por')}


@require_POST
@permiso_requerido('facturas.cambiar_estado')
def cambiar_estado(request, pk):
    factura = get_object_or_404(Factura, pk=pk)
    ident = request.POST.get('estado', '')
    estado = EstadoPedido.objects.filter(pk=int(ident)).first() if ident.isdigit() else None
    try:
        if estado is None:
            raise ReglaNegocioError('Elija el nuevo estado.')
        servicios.cambiar_estado(request.user, factura, estado, request.POST.get('nota'))
        messages.success(request, f'Estado cambiado a «{estado.nombre}».')
    except ReglaNegocioError as e:
        messages.error(request, str(e))
    return redirect('facturas:detalle', pk=pk)


@require_POST
@permiso_requerido('facturas.convertir_factura')
def convertir(request, pk):
    factura = get_object_or_404(Factura, pk=pk)
    try:
        manual = forms.a_manual(request.POST.get('codigo_manual'), request.POST.get('fecha_factura'), request.POST.get('tasa_manual'))
        factura = servicios.convertir(request.user, factura, manual)
        messages.success(request, f'Factura {factura.codigo} emitida.')
    except ReglaNegocioError as e:
        messages.error(request, str(e))
    return redirect('facturas:detalle', pk=pk)


@require_POST
@permiso_requerido('facturas.view_factura')
def anular(request, pk):
    factura = get_object_or_404(Factura, pk=pk)
    try:
        servicios.anular(request.user, factura, request.POST.get('motivo'))
        messages.success(request, 'Borrador descartado.' if factura.es_borrador else f'Factura {factura.codigo} anulada.')
    except ReglaNegocioError as e:
        messages.error(request, str(e))
    return redirect('facturas:detalle', pk=pk)


@require_POST
@permiso_requerido('facturas.asignar_factura')
def asignar(request, pk):
    factura = get_object_or_404(Factura, pk=pk)
    ident = request.POST.get('vendedora', '')
    User = get_user_model()
    vendedora = User.objects.filter(pk=int(ident)).first() if ident.isdigit() else None
    try:
        servicios.asignar_vendedora(request.user, factura, vendedora)
        nombre = vendedora.get_full_name() or vendedora.username
        messages.success(request, f'Asignada a {nombre}.')
    except ReglaNegocioError as e:
        messages.error(request, str(e))
    return redirect('facturas:detalle', pk=pk)


@require_POST
@permiso_requerido('facturas.archivar_factura')
def archivar(request, pk):
    factura = get_object_or_404(Factura, pk=pk)
    try:
        servicios.archivar(request.user, factura)
        messages.success(request, f'Factura {factura.codigo} archivada.')
    except ReglaNegocioError as e:
        messages.error(request, str(e))
    if request.POST.get('siguiente') == 'lista':
        return redirect('facturas:lista')
    return redirect('facturas:detalle', pk=pk)


@require_POST
@permiso_requerido('facturas.archivar_factura')
def desarchivar(request, pk):
    factura = get_object_or_404(Factura, pk=pk)
    try:
        servicios.desarchivar(request.user, factura)
        messages.success(request, f'Factura {factura.codigo} restaurada a la lista activa.')
    except ReglaNegocioError as e:
        messages.error(request, str(e))
    if request.POST.get('siguiente') == 'archivadas':
        return redirect(f"{redirect('facturas:lista').url}?tienda=archivadas")
    return redirect('facturas:detalle', pk=pk)
