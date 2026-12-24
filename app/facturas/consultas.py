"""Consultas de lectura: Por cobrar, lista agrupada por mes y resumen del cliente. Una sola fuente para todos los totales."""
import re
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db.models import Count, DateField, F, Q, Sum
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from catalogos.models import Categoria, EstadoPedido
from tasas.servicios import SinTasaError, tasa_vigente

from .models import Factura
from .servicios import cuantizar, total_en_bs

MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre']


def tasa_hoy():
    """La tasa vigente (fuente activa) o None si todavía no hay."""
    try:
        return tasa_vigente()
    except SinTasaError:
        return None


def emitidas_vigentes():
    return Factura.objects.filter(tipo=Factura.Tipo.FACTURA, anulada=False)


def por_cobrar(cliente=None, tasa=None):
    """Suma de saldos de facturas emitidas no anuladas, en $ y en Bs a la tasa de hoy, y cuántas tienen saldo."""
    qs = emitidas_vigentes().filter(saldo__gt=0)
    if cliente is not None:
        qs = qs.filter(cliente=cliente)
    agg = qs.aggregate(total=Sum('saldo'), n=Count('id'))
    total = cuantizar(agg['total'] or Decimal('0'))
    tasa = tasa if tasa is not None else tasa_hoy()
    return {'total': total, 'bs': total_en_bs(total, tasa.valor) if tasa else None, 'n': agg['n'] or 0, 'tasa': tasa}


def bs_de(factura, tasa):
    """Total en Bs de una factura: el guardado al emitir; el de un borrador, a la tasa de hoy."""
    if factura.es_emitida and factura.total_bs is not None:
        return factura.total_bs
    return total_en_bs(factura.total, tasa.valor) if tasa else None


def anotar(facturas, tasa):
    for f in facturas:
        f.bs = bs_de(f, tasa)
        f.saldo_bs = total_en_bs(f.saldo, tasa.valor) if tasa else None
    return facturas


def fecha_orden():
    """Fecha por la que se agrupa y filtra: la fecha original de la factura (la del día de creación en un borrador)."""
    return Coalesce(F('fecha_factura'), TruncDate('creada_en'), output_field=DateField())


def nombre_mes(fecha):
    base = MESES[fecha.month - 1].capitalize()
    return base if fecha.year == timezone.localdate().year else f'{base} {fecha.year}'


def agrupar_por_mes(facturas):
    """[(etiqueta del mes, [facturas])] en el orden recibido."""
    grupos, actual = [], None
    for f in facturas:
        clave = (f.fecha.year, f.fecha.month)
        if actual != clave:
            grupos.append((nombre_mes(f.fecha), []))
            actual = clave
        grupos[-1][1].append(f)
    return grupos


def meses_disponibles():
    """[(valor 'YYYY-MM', etiqueta)] de los meses con facturas."""
    vistos = []
    for fecha in Factura.objects.annotate(f=fecha_orden()).order_by('-f').values_list('f', flat=True):
        clave = f'{fecha.year}-{fecha.month:02d}'
        if clave not in [v for v, _ in vistos]:
            vistos.append((clave, f'{MESES[fecha.month - 1].capitalize()} {fecha.year}'))
    return vistos


def alertas_guardado():
    """Resumen de facturas activas (no archivadas ni anuladas) que llevan >= 10 días guardadas listas para entregar."""
    candidatas = list(emitidas_vigentes().filter(
        archivada=False, disponible_desde__isnull=False,
        estado_pedido__cuenta_dias_guardado=True, estado_pedido__es_final=False
    ).select_related('cliente', 'categoria', 'estado_pedido'))
    con_alerta = [f for f in candidatas if (f.dias_guardada or 0) >= 10]
    con_alerta.sort(key=lambda f: (-(f.dias_guardada or 0), f.pk))
    return {
        'facturas': con_alerta,
        'n': len(con_alerta),
        'd10': sum(1 for f in con_alerta if 10 <= f.dias_guardada < 13),
        'd13': sum(1 for f in con_alerta if 13 <= f.dias_guardada < 15),
        'd15': sum(1 for f in con_alerta if f.dias_guardada == 15),
        'vencidas': sum(1 for f in con_alerta if f.dias_guardada > 15),
    }


def filtrar(params, base=None, ocultar_archivadas=False, usuario=None):
    """Aplica q, tienda, pedido, pago, vendedora y mes. Devuelve (queryset, filtros normalizados).

    En la lista principal (`ocultar_archivadas=True`) las facturas pagadas/archivadas no se muestran por defecto,
    salvo que se elija la pestaña «Archivadas» (`tienda=archivadas`) o el filtro de pago «Pagado» (`pago=pagado`).
    """
    qs = (base if base is not None else Factura.objects.all()).select_related(
        'cliente__prefijo_telefono__pais', 'categoria', 'estado_pedido', 'asignada_a'
    )
    qs = qs.exclude(tipo=Factura.Tipo.BORRADOR, anulada=True)  # los borradores descartados no se listan
    f = {'q': (params.get('q') or '').strip(), 'tienda': params.get('tienda') or '', 'pedido': params.get('pedido') or '',
         'pago': params.get('pago') or '', 'vendedora': params.get('vendedora') or '', 'mes': params.get('mes') or ''}
    for termino in f['q'].split():
        digitos = re.sub(r'\D', '', termino) if re.fullmatch(r'[\d+\-]+', termino) else ''  # «T01» es un código, no un teléfono
        cond = (Q(cliente__nombre__icontains=termino) | Q(cliente__apellido__icontains=termino) | Q(codigo__icontains=termino))
        if digitos:
            cond |= Q(cliente__numero__contains=digitos)
            cond |= Q(cliente__prefijo_telefono__codigo__contains=digitos)
        qs = qs.filter(cond)
    if f['tienda'] == 'borradores':
        qs = qs.filter(tipo=Factura.Tipo.BORRADOR)
    elif f['tienda'] == 'archivadas':
        qs = qs.filter(tipo=Factura.Tipo.FACTURA, archivada=True)
    elif f['tienda'].isdigit():
        qs = qs.filter(categoria_id=int(f['tienda']))
    else:
        f['tienda'] = ''
    if f['pedido'].isdigit():
        qs = qs.filter(tipo=Factura.Tipo.FACTURA, estado_pedido_id=int(f['pedido']))
    else:
        f['pedido'] = ''
    if f['pago'] in Factura.EstadoPago.values:
        qs = qs.filter(tipo=Factura.Tipo.FACTURA, estado_pago=f['pago'])
    else:
        f['pago'] = ''
    if f['vendedora'] == 'mias' and getattr(usuario, 'pk', None):
        qs = qs.filter(asignada_a_id=usuario.pk)
    elif f['vendedora'].isdigit():
        qs = qs.filter(asignada_a_id=int(f['vendedora']))
    else:
        f['vendedora'] = ''
    if ocultar_archivadas and f['tienda'] != 'archivadas' and f['pago'] != Factura.EstadoPago.PAGADO:
        qs = qs.filter(archivada=False)
    m = re.fullmatch(r'(\d{4})-(\d{2})', f['mes'])
    qs = qs.annotate(fecha_orden=fecha_orden())
    if m and 1 <= int(m.group(2)) <= 12:
        qs = qs.filter(fecha_orden__year=int(m.group(1)), fecha_orden__month=int(m.group(2)))
    else:
        f['mes'] = ''
    return qs.order_by('-fecha_orden', '-id'), f


def opciones_filtros():
    User = get_user_model()
    vendedoras = list(User.objects.filter(
        Q(is_active=True, is_superuser=False) | Q(facturas_asignadas__isnull=False)
    ).exclude(is_superuser=True).distinct().order_by('first_name', 'last_name', 'username'))
    return {'tiendas': Categoria.objects.filter(activo=True).order_by('nombre'),
            'estados': EstadoPedido.objects.filter(activo=True).order_by('orden', 'id'),
            'pagos': Factura.EstadoPago.choices, 'vendedoras': vendedoras, 'meses': meses_disponibles()}


def resumen_cliente(cliente, tasa=None):
    """Compras totales, por tienda y lo que debe (mismos números que Por cobrar)."""
    emitidas = emitidas_vigentes().filter(cliente=cliente)
    por_tienda = {r['categoria_id']: r['n'] for r in emitidas.values('categoria_id').annotate(n=Count('id'))}
    tiendas = [(c, por_tienda.get(c.pk, 0)) for c in Categoria.objects.order_by('nombre') if c.activo or por_tienda.get(c.pk)]
    return {'compras': emitidas.count(), 'por_tienda': tiendas, 'debe': por_cobrar(cliente=cliente, tasa=tasa)}
