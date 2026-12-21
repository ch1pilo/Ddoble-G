"""Pantalla de abonos: registrar (con vista previa calculada en el servidor por HTMX) y anular."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from bitacora.servicios import ReglaNegocioError
from catalogos.models import FormaPago
from nucleo.permisos import permiso_requerido
from tasas.servicios import tasa_para_fecha

from . import consultas, servicios
from .forms import decimal_es, fecha_iso, tasa_texto
from .models import Abono, Factura


def _factura_abonable(pk):
    return get_object_or_404(Factura.objects.select_related('cliente', 'categoria'), pk=pk)


def _leer(post):
    moneda = post.get('moneda') if post.get('moneda') in Abono.Moneda.values else Abono.Moneda.USD
    ident = post.get('forma_pago', '')
    forma = FormaPago.objects.filter(pk=int(ident)).first() if ident.isdigit() else None
    return {'moneda': moneda, 'monto_txt': post.get('monto', ''), 'forma': forma, 'referencia': post.get('referencia', ''),
            'fecha_txt': post.get('fecha', ''), 'tasa_txt': '' if post.get('tasa_reset') else post.get('tasa', '')}


def _previa(factura, raw):
    """Equivalente y «saldo después» con las mismas funciones que usa el registro. Tolera datos a medias."""
    saldo = factura.saldo
    previa = {'saldo': saldo, 'monto_usd': None, 'despues': None, 'despues_bs': None, 'tasa': None, 'tasa_valor': None, 'error': ''}
    try:
        monto = decimal_es(raw['monto_txt'])
    except ReglaNegocioError as e:
        previa['error'] = str(e)
        return previa
    if monto is None or monto <= 0:
        return previa
    try:
        fecha = fecha_iso(raw['fecha_txt']) if factura.es_manual else None
        monto_usd, tasa, tasa_valor, _ = servicios.equivalente_abono(factura, raw['moneda'], monto, fecha, raw['tasa_txt'])
    except ReglaNegocioError as e:  # sin tasa, fecha inválida
        previa['error'] = str(e)
        return previa
    previa['tasa'], previa['tasa_valor'] = tasa, tasa_valor
    if monto_usd > saldo and not (raw['moneda'] == Abono.Moneda.VES and monto_usd - saldo <= servicios.TOLERANCIA_REDONDEO):
        previa.update(monto_usd=monto_usd, error=f'El abono es mayor que el saldo de la factura ({saldo} $).')
        return previa
    monto_usd = min(monto_usd, saldo)
    despues = saldo - monto_usd
    hoy = consultas.tasa_hoy()
    previa.update(monto_usd=monto_usd, despues=despues, despues_bs=servicios.total_en_bs(despues, hoy.valor) if hoy else None)
    return previa


def _contexto(factura, raw, errores=None):
    formas = list(servicios.formas_para(raw['moneda']))
    forma = raw['forma'] if raw['forma'] in formas else (formas[0] if formas else None)
    if factura.es_manual and raw['moneda'] == Abono.Moneda.VES and not raw['tasa_txt'].strip():
        try:  # se propone la tasa registrada más reciente hasta la fecha del abono
            propuesta = tasa_para_fecha(fecha_iso(raw['fecha_txt']) or servicios.hoy())
        except ReglaNegocioError:
            propuesta = None
        raw = {**raw, 'tasa_txt': tasa_texto(propuesta.valor) if propuesta else ''}
    return {'seccion': 'facturas', 'f': factura, 'raw': raw, 'formas': formas, 'forma': forma, 'hoy': servicios.hoy(),
            'previa': _previa(factura, raw), 'errores': errores or []}


def _redirigir_si_no_abonable(request, factura):
    if not factura.es_emitida or factura.anulada or factura.saldo <= 0:
        messages.error(request, 'Esta factura no admite abonos (debe estar emitida, sin anular y con saldo).')
        return redirect('facturas:detalle', pk=factura.pk)
    return None


@permiso_requerido('facturas.registrar_abono')
def abono(request, pk):
    factura = _factura_abonable(pk)
    redireccion = _redirigir_si_no_abonable(request, factura)
    if redireccion:
        return redireccion
    errores = []
    if request.method == 'POST':
        raw = _leer(request.POST)
        try:
            monto = decimal_es(raw['monto_txt'])
            if monto is None:
                raise ReglaNegocioError('Escriba el monto del abono.')
            servicios.registrar_abono(request.user, factura, {'moneda': raw['moneda'], 'monto': monto, 'forma_pago': raw['forma'],
                                                               'referencia': raw['referencia'], 'tasa': raw['tasa_txt'],
                                                               'fecha': fecha_iso(raw['fecha_txt']) if factura.es_manual else None})
            messages.success(request, 'Abono registrado.')
            return redirect('facturas:detalle', pk=pk)
        except ReglaNegocioError as e:
            errores.append(str(e))
    else:
        raw = {'moneda': Abono.Moneda.USD, 'monto_txt': '', 'forma': None, 'referencia': '', 'fecha_txt': servicios.hoy().isoformat(), 'tasa_txt': ''}
    return render(request, 'facturas/abono.html', _contexto(factura, raw, errores))


@require_POST
@permiso_requerido('facturas.registrar_abono')
def abono_vista(request, pk):
    """Solo la vista previa (tasa del día, equivalente y saldo después)."""
    factura = _factura_abonable(pk)
    return render(request, 'facturas/_abono_previa.html', _contexto(factura, _leer(request.POST)))


@require_POST
@permiso_requerido('facturas.registrar_abono')
def abono_campos(request, pk):
    """Formas de pago y referencia según la moneda y la forma elegidas, más la vista previa (OOB)."""
    factura = _factura_abonable(pk)
    contexto = _contexto(factura, _leer(request.POST))
    contexto['oob'] = True
    return render(request, 'facturas/_abono_campos.html', contexto)


@require_POST
@permiso_requerido('facturas.anular_abono')
def abono_anular(request, pk, abono_pk):
    factura = get_object_or_404(Factura, pk=pk)
    ab = get_object_or_404(Abono, pk=abono_pk, factura=factura)
    try:
        servicios.anular_abono(request.user, ab, request.POST.get('motivo'))
        messages.success(request, 'Abono anulado.')
    except ReglaNegocioError as e:
        messages.error(request, str(e))
    return redirect('facturas:detalle', pk=pk)
