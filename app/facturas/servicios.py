"""Reglas de negocio de las facturas (todas en el backend): borradores, numeración, totales, edición y anulación.

Todo es Decimal (nunca float): montos en $ con 2 decimales, tasa con 4. Cada cambio queda en la bitácora.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from bitacora.models import Bitacora
from bitacora.servicios import ReglaNegocioError, instantanea, registrar
from catalogos.models import Categoria, EscalaDescuento, EstadoPedido
from tasas.servicios import tasa_vigente

from .models import Factura, HistorialEstado, ItemFactura

CENT = Decimal('0.01')
MAXIMO = Decimal('9999999999.99')


def cuantizar(valor):
    return Decimal(valor).quantize(CENT, rounding=ROUND_HALF_UP)


def exigir(usuario, permiso):
    if not getattr(usuario, 'is_authenticated', False) or not usuario.is_active or not usuario.has_perm(permiso):
        raise PermissionDenied('No tiene permiso para realizar esta acción.')


# --- Cálculo ---------------------------------------------------------------------------------
def validar_items(items):
    """Devuelve las líneas limpias [{descripcion, cantidad, precio_unitario, subtotal}] o lanza ReglaNegocioError."""
    limpios = []
    for i, it in enumerate(items or [], start=1):
        descripcion = (it.get('descripcion') or '').strip()
        cantidad, precio = it.get('cantidad'), it.get('precio_unitario')
        if not descripcion:
            raise ReglaNegocioError(f'Artículo {i}: escriba la descripción.')
        if len(descripcion) > 200:
            raise ReglaNegocioError(f'Artículo {i}: la descripción es demasiado larga.')
        if isinstance(cantidad, bool) or not isinstance(cantidad, int) or cantidad < 1:
            raise ReglaNegocioError(f'Artículo {i}: la cantidad debe ser un número entero mayor que cero.')
        if cantidad > 100000:
            raise ReglaNegocioError(f'Artículo {i}: la cantidad es demasiado grande.')
        if not isinstance(precio, Decimal) or precio < 0 or not precio.is_finite():
            raise ReglaNegocioError(f'Artículo {i}: el precio no puede ser negativo.')
        precio = cuantizar(precio)
        subtotal = cuantizar(precio * cantidad)
        if subtotal > MAXIMO:
            raise ReglaNegocioError(f'Artículo {i}: el monto es demasiado grande.')
        limpios.append({'descripcion': descripcion, 'cantidad': cantidad, 'precio_unitario': precio, 'subtotal': subtotal})
    if not limpios:
        raise ReglaNegocioError('Agregue al menos un artículo.')
    return limpios


def calcular_totales(items, descuento_tipo, descuento_valor, envio):
    """items ya limpios. Devuelve subtotal, descuento_monto, envio y total (Decimal, 2 decimales)."""
    subtotal = cuantizar(sum((i['subtotal'] for i in items), Decimal('0')))
    descuento_valor = cuantizar(descuento_valor or Decimal('0'))
    envio = cuantizar(envio or Decimal('0'))
    if envio < 0:
        raise ReglaNegocioError('El envío no puede ser negativo.')
    if descuento_valor < 0:
        raise ReglaNegocioError('El descuento no puede ser negativo.')
    if descuento_tipo == Factura.DescuentoTipo.PORCENTAJE:
        if descuento_valor > 100:
            raise ReglaNegocioError('El descuento en porcentaje no puede pasar de 100 %.')
        monto = cuantizar(subtotal * descuento_valor / Decimal('100'))
    elif descuento_tipo == Factura.DescuentoTipo.MONTO:
        if descuento_valor > subtotal:
            raise ReglaNegocioError('El descuento no puede ser mayor que el subtotal.')
        monto = descuento_valor
    else:
        raise ReglaNegocioError('Tipo de descuento no válido.')
    total = cuantizar(subtotal - monto + envio)
    if total > MAXIMO:
        raise ReglaNegocioError('El total es demasiado grande.')
    return {'subtotal': subtotal, 'descuento_monto': monto, 'envio': envio, 'total': total}


def total_en_bs(total, tasa_valor):
    return cuantizar(Decimal(total) * Decimal(tasa_valor))


def recalcular_pago(factura, guardar=True):
    """Único lugar donde se calculan pagado, saldo y estado de pago. El Sprint 4 lo extiende sumando los abonos."""
    factura.pagado = Decimal('0.00')
    factura.saldo = max(cuantizar(factura.total - factura.pagado), Decimal('0.00'))
    if factura.saldo <= 0:
        factura.estado_pago = Factura.EstadoPago.PAGADO
    elif factura.pagado > 0:
        factura.estado_pago = Factura.EstadoPago.PARCIAL
    else:
        factura.estado_pago = Factura.EstadoPago.PENDIENTE
    if guardar:
        factura.save(update_fields=['pagado', 'saldo', 'estado_pago', 'actualizada_en'])
    return factura


# --- Avisos de descuento --------------------------------------------------------------------
def compras_del_cliente(cliente, categoria):
    """Facturas emitidas NO anuladas del cliente en esa tienda (los borradores no cuentan)."""
    return Factura.objects.filter(cliente=cliente, categoria=categoria, tipo=Factura.Tipo.FACTURA, anulada=False).count()


def aviso_descuento(cliente, categoria):
    """None si la tienda no cuenta compras. Si no, {'compras': N, 'porcentaje': P|None, 'texto': ...}. Solo es un aviso."""
    if cliente is None or categoria is None or not categoria.cuenta_compras:
        return None
    n = compras_del_cliente(cliente, categoria)
    escala = (EscalaDescuento.objects.filter(categoria=categoria, activo=True, desde_compra__lte=n + 1)
              .order_by('-desde_compra').first())
    porcentaje = escala.porcentaje if escala else None
    plural = 'compra' if n == 1 else 'compras'
    if porcentaje is None:
        texto = f'{cliente} lleva {n} {plural} en {categoria.nombre}. Según la escala todavía no le corresponde descuento.'
    else:
        from nucleo.templatetags.formato import pct
        texto = f'{cliente} lleva {n} {plural} en {categoria.nombre}. Según la escala le corresponde {pct(porcentaje)} % de descuento.'
    return {'compras': n, 'porcentaje': porcentaje, 'texto': texto}


# --- Escritura -----------------------------------------------------------------------------
def foto(factura):
    datos = instantanea(factura)
    datos['items'] = [{'descripcion': i.descripcion, 'cantidad': i.cantidad, 'precio_unitario': str(i.precio_unitario),
                       'subtotal': str(i.subtotal)} for i in factura.items.all()]
    return datos


def _guardar_items(factura, items):
    factura.items.all().delete()
    ItemFactura.objects.bulk_create([ItemFactura(factura=factura, **i) for i in items])


def _aplicar_totales(factura, items, datos):
    totales = calcular_totales(items, datos.get('descuento_tipo', Factura.DescuentoTipo.PORCENTAJE),
                               datos.get('descuento_valor'), datos.get('envio'))
    factura.descuento_tipo = datos.get('descuento_tipo', Factura.DescuentoTipo.PORCENTAJE)
    factura.descuento_valor = cuantizar(datos.get('descuento_valor') or 0)
    factura.descuento_monto = totales['descuento_monto']
    factura.envio, factura.subtotal, factura.total = totales['envio'], totales['subtotal'], totales['total']
    if factura.es_emitida and factura.tasa_valor:
        factura.total_bs = total_en_bs(factura.total, factura.tasa_valor)


def crear_borrador(usuario, datos):
    """datos: cliente, categoria, items [{descripcion, cantidad(int), precio_unitario(Decimal)}], descuento_tipo, descuento_valor, envio."""
    exigir(usuario, 'facturas.add_factura')
    cliente, categoria = datos.get('cliente'), datos.get('categoria')
    if cliente is None:
        raise ReglaNegocioError('Elija el cliente.')
    if categoria is None:
        raise ReglaNegocioError('Elija la tienda.')
    if not cliente.activo:
        raise ReglaNegocioError('El cliente está desactivado.')
    if not categoria.activo:
        raise ReglaNegocioError('La tienda está desactivada.')
    items = validar_items(datos.get('items'))
    with transaction.atomic():
        factura = Factura(cliente=cliente, categoria=categoria, creada_por=usuario)
        _aplicar_totales(factura, items, datos)
        recalcular_pago(factura, guardar=False)
        factura.save()
        _guardar_items(factura, items)
        registrar(usuario, Bitacora.Accion.CREAR, factura, None, foto(factura))
    return factura


def editar(usuario, factura, datos):
    """El borrador se edita libre; la factura emitida solo artículos, descuento y envío (nunca número, código, tienda ni cliente)."""
    with transaction.atomic():
        factura = Factura.objects.select_for_update().get(pk=factura.pk)
        if factura.anulada:
            raise ReglaNegocioError('Una factura anulada no se puede editar.')
        if factura.es_borrador:
            exigir(usuario, 'facturas.add_factura')
            cliente, categoria = datos.get('cliente') or factura.cliente, datos.get('categoria') or factura.categoria
            if not categoria.activo and categoria.pk != factura.categoria_id:
                raise ReglaNegocioError('La tienda está desactivada.')
            if not cliente.activo and cliente.pk != factura.cliente_id:
                raise ReglaNegocioError('El cliente está desactivado.')
            factura.cliente, factura.categoria = cliente, categoria
        else:
            exigir(usuario, 'facturas.change_factura')
            if datos.get('cliente') and datos['cliente'].pk != factura.cliente_id:
                raise ReglaNegocioError('No se puede cambiar el cliente de una factura emitida.')
            if datos.get('categoria') and datos['categoria'].pk != factura.categoria_id:
                raise ReglaNegocioError('No se puede cambiar la tienda de una factura emitida.')
        items = validar_items(datos.get('items'))
        antes = foto(factura)
        _aplicar_totales(factura, items, datos)
        recalcular_pago(factura, guardar=False)
        factura.save()
        _guardar_items(factura, items)
        registrar(usuario, Bitacora.Accion.EDITAR, factura, antes, foto(factura))
    return factura


def convertir(usuario, factura):
    """Borrador -> factura. Número consecutivo por tienda, código, foto de la compra N.º y de la tasa; todo en una transacción."""
    exigir(usuario, 'facturas.convertir_factura')
    with transaction.atomic():
        factura = Factura.objects.select_for_update().get(pk=factura.pk)
        if factura.anulada:
            raise ReglaNegocioError('Un borrador descartado no se puede convertir.')
        if not factura.es_borrador:
            raise ReglaNegocioError('Esta factura ya fue emitida.')
        categoria = Categoria.objects.select_for_update().get(pk=factura.categoria_id)
        if not categoria.activo:
            raise ReglaNegocioError('La tienda está desactivada.')
        if not factura.cliente.activo:
            raise ReglaNegocioError('El cliente está desactivado.')
        if not factura.items.exists():
            raise ReglaNegocioError('Agregue al menos un artículo.')
        tasa = tasa_vigente()  # lanza SinTasaError (ReglaNegocioError) si no hay tasa
        estado = EstadoPedido.objects.filter(activo=True).order_by('orden', 'id').first()
        if estado is None:
            raise ReglaNegocioError('No hay ningún estado del pedido activo. Cree uno en Ajustes.')
        antes = foto(factura)
        numero = categoria.ultimo_numero + 1
        factura.numero = numero
        factura.codigo = f'{categoria.prefijo}{numero:02d}'
        factura.numero_compra = compras_del_cliente(factura.cliente, categoria) + 1 if categoria.cuenta_compras else None
        factura.tipo = Factura.Tipo.FACTURA
        factura.tasa, factura.tasa_valor = tasa, tasa.valor
        factura.total_bs = total_en_bs(factura.total, tasa.valor)
        factura.estado_pedido = estado
        factura.emitida_en = timezone.now()
        recalcular_pago(factura, guardar=False)
        factura.save()
        Categoria.objects.filter(pk=categoria.pk).update(ultimo_numero=numero)
        _registrar_estado_inicial(usuario, factura, estado)
        registrar(usuario, Bitacora.Accion.EMITIR, factura, antes, foto(factura))
    return factura


def _registrar_estado_inicial(usuario, factura, estado):
    HistorialEstado.objects.create(factura=factura, estado_anterior=None, estado_nuevo=estado, usuario=usuario, nota='Factura creada')


def anular(usuario, factura, motivo):
    """Anula una factura emitida (permiso anular_factura) o descarta un borrador (permiso add_factura). Motivo obligatorio."""
    motivo = (motivo or '').strip()
    if not motivo:
        raise ReglaNegocioError('Debe escribir el motivo de la anulación.')
    with transaction.atomic():
        factura = Factura.objects.select_for_update().get(pk=factura.pk)
        exigir(usuario, 'facturas.add_factura' if factura.es_borrador else 'facturas.anular_factura')
        if factura.anulada:
            raise ReglaNegocioError('Ya está anulada.')
        antes = foto(factura)
        factura.anulada, factura.motivo_anulacion, factura.anulada_en = True, motivo[:255], timezone.now()
        factura.save(update_fields=['anulada', 'motivo_anulacion', 'anulada_en', 'actualizada_en'])
        registrar(usuario, Bitacora.Accion.ANULAR, factura, antes, foto(factura), motivo)
    return factura


def cambiar_estado(usuario, factura, estado, nota=''):
    """Cambia el estado del pedido de una factura emitida no anulada y lo anota en el historial."""
    exigir(usuario, 'facturas.cambiar_estado')
    with transaction.atomic():
        factura = Factura.objects.select_for_update().select_related('estado_pedido').get(pk=factura.pk)
        if not factura.es_emitida or factura.anulada:
            raise ReglaNegocioError('Solo las facturas emitidas y no anuladas cambian de estado.')
        if not estado.activo:
            raise ReglaNegocioError('Ese estado está desactivado.')
        actual = factura.estado_pedido
        if actual is not None and actual.pk == estado.pk:
            raise ReglaNegocioError('El pedido ya está en ese estado.')
        if actual is not None and actual.es_final:
            raise ReglaNegocioError(f'El pedido ya está en «{actual.nombre}», que es un estado final.')
        antes = instantanea(factura)
        factura.estado_pedido = estado
        factura.save(update_fields=['estado_pedido', 'actualizada_en'])
        HistorialEstado.objects.create(factura=factura, estado_anterior=actual, estado_nuevo=estado, usuario=usuario,
                                       nota=(nota or '').strip()[:255])
        registrar(usuario, Bitacora.Accion.ESTADO, factura, antes, instantanea(factura), (nota or '').strip())
    return factura
