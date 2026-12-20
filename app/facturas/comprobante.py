"""Datos del comprobante (factura o cotización) para mostrar, descargar y compartir. Mismos totales que el detalle."""
import re
import unicodedata

from catalogos.tienda import datos_tienda

from . import consultas, servicios


def _slug(texto):
    ascii_ = unicodedata.normalize('NFKD', texto or '').encode('ascii', 'ignore').decode()
    return re.sub(r'[^A-Za-z0-9]+', '-', ascii_).strip('-') or 'Cliente'


def nombre_archivo(factura):
    """«Factura-S13-Luisa-Paz» (sin extensión); una cotización lleva «Cotizacion»."""
    cliente = _slug(f'{factura.cliente.nombre} {factura.cliente.apellido}')
    return f'Factura-{factura.codigo}-{cliente}' if factura.es_emitida else f'Cotizacion-{cliente}'


def datos(factura):
    tienda = datos_tienda()
    tasa = consultas.tasa_hoy()
    consultas.anotar([factura], tasa)
    abonos = list(factura.abonos.filter(anulado=False).select_related('forma_pago')) if factura.pk else []
    cliente = factura.cliente
    if factura.es_emitida:
        texto = (f'Hola {cliente.nombre}, te comparto el comprobante de tu factura {factura.codigo} de {tienda["nombre"]}.')
    else:
        texto = f'Hola {cliente.nombre}, te comparto la cotización de {tienda["nombre"]}.'
    return {'tienda': tienda, 'f': factura, 'items': factura.items.all(), 'abonos': abonos, 'tasa': tasa,
            'es_cotizacion': factura.es_borrador, 'archivo': nombre_archivo(factura), 'whatsapp': cliente.whatsapp, 'texto': texto}


def comprobante_disponible(factura):
    """Se puede generar para facturas emitidas y para borradores (cotización), nunca para las anuladas."""
    return not factura.anulada
