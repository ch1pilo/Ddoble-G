"""Reglas de negocio de las facturas (todas en el backend): borradores, numeración, totales, edición y anulación.

Todo es Decimal (nunca float): montos en $ con 2 decimales, tasa con 4. Cada cambio queda en la bitácora.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from bitacora.models import Bitacora
from bitacora.servicios import ReglaNegocioError, instantanea, registrar
from catalogos.models import Categoria, ContadorFactura, EscalaDescuento, EstadoPedido, FormaPago
from catalogos.tienda import archivar_pagadas_automatico, fecha_corte_numeracion
from tasas.servicios import tasa_para_fecha, tasa_vigente, valor_escrito

from .models import Abono, Factura, HistorialEstado, ItemFactura

CENT = Decimal('0.01')
MAXIMO = Decimal('9999999999.99')


def cuantizar(valor):
    return Decimal(valor).quantize(CENT, rounding=ROUND_HALF_UP)


def hoy():
    return timezone.localdate()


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


def pagado_vigente(factura):
    """Suma en $ de los abonos NO anulados de la factura."""
    if not factura.pk:
        return Decimal('0.00')
    total = factura.abonos.filter(anulado=False).aggregate(t=Sum('monto_usd'))['t']
    return cuantizar(total or Decimal('0'))


def recalcular_pago(factura, guardar=True):
    """Único lugar donde se calculan pagado, saldo y estado de pago.

    El archivado automático al quedar pagada solo ocurre si `archivar_pagadas_automatico()` está activo;
    si la factura vuelve a tener saldo, se desarchiva para que no quede oculta con deuda.
    """
    factura.pagado = pagado_vigente(factura)
    factura.saldo = max(cuantizar(factura.total - factura.pagado), Decimal('0.00'))
    if factura.saldo <= 0:
        factura.estado_pago = Factura.EstadoPago.PAGADO
    elif factura.pagado > 0:
        factura.estado_pago = Factura.EstadoPago.PARCIAL
    else:
        factura.estado_pago = Factura.EstadoPago.PENDIENTE
    if not factura.es_emitida or factura.anulada or factura.estado_pago != Factura.EstadoPago.PAGADO:
        if not factura.es_emitida or factura.anulada or factura.saldo > 0:
            factura.archivada = False
            factura.archivada_en = None
    elif archivar_pagadas_automatico() and not factura.archivada:
        factura.archivada = True
        factura.archivada_en = timezone.now()
    if guardar:
        factura.save(update_fields=['pagado', 'saldo', 'estado_pago', 'archivada', 'archivada_en', 'actualizada_en'])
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


def vendedoras_elegibles(incluir=None):
    """Usuarios activos (no superusuarios) a quienes se puede asignar una factura o cobro."""
    User = get_user_model()
    qs = User.objects.filter(is_active=True, is_superuser=False)
    if incluir is not None and getattr(incluir, 'pk', None) and not incluir.is_superuser:
        qs = (qs | User.objects.filter(pk=incluir.pk)).distinct()
    return list(qs.order_by('first_name', 'last_name', 'username'))


def _resolver_asignada(usuario, propuesta):
    """Determina la vendedora inicial al crear un borrador: si `usuario` tiene `asignar_factura` y eligió una, usa esa; si no, `usuario`."""
    if propuesta is not None and usuario.has_perm('facturas.asignar_factura'):
        if not propuesta.is_active:
            raise ReglaNegocioError('La vendedora elegida está desactivada.')
        return propuesta
    return usuario


def crear_borrador(usuario, datos):
    """datos: cliente, categoria, items [{descripcion, cantidad(int), precio_unitario(Decimal)}], descuento_tipo, descuento_valor, envio, asignada_a."""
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
    asignada = _resolver_asignada(usuario, datos.get('asignada_a'))
    with transaction.atomic():
        factura = Factura(cliente=cliente, categoria=categoria, creada_por=usuario, asignada_a=asignada)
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
        if 'asignada_a' in datos and datos['asignada_a'] is not None and usuario.has_perm('facturas.asignar_factura'):
            nueva_asig = datos['asignada_a']
            if not nueva_asig.is_active and nueva_asig.pk != factura.asignada_a_id:
                raise ReglaNegocioError('La vendedora elegida está desactivada.')
            factura.asignada_a = nueva_asig
        _aplicar_totales(factura, items, datos)
        pagado = pagado_vigente(factura)
        if factura.total < pagado:
            raise ReglaNegocioError(f'El nuevo total ({factura.total} $) queda por debajo de lo ya pagado ({pagado} $). '
                                    'Anule primero los abonos que sobran.')
        recalcular_pago(factura, guardar=False)
        factura.save()
        _guardar_items(factura, items)
        registrar(usuario, Bitacora.Accion.EDITAR, factura, antes, foto(factura))
    return factura


def resolver_tasa(fecha, texto=None):
    """(TasaCambio|None, valor) de una fecha pasada: la escrita a mano si la hay; si no, la registrada más reciente hasta ese día.

    Nunca crea filas de TasaCambio (afectarían la tasa vigente). Si no hay ninguna, pide la «Tasa BCV de ese día».
    """
    propuesta = tasa_para_fecha(fecha)
    texto = '' if texto is None else str(texto).strip()
    if texto:
        valor = valor_escrito(texto)
        return (propuesta if propuesta is not None and propuesta.valor == valor else None), valor
    if propuesta is not None:
        return propuesta, propuesta.valor
    raise ReglaNegocioError(f'No hay una tasa registrada hasta el {fecha:%d/%m/%Y}: escriba la «Tasa BCV de ese día».')


CODIGO_MANUAL_MAXIMO = 30


def _codigo_manual(categoria, texto):
    """Texto libre de la dueña, recortado. No se repite en la tienda entre las manuales (anuladas incluidas)."""
    codigo = (texto or '').strip()
    if not codigo:
        raise ReglaNegocioError('Escriba el número de factura tal cual aparece en su control.')
    if len(codigo) > CODIGO_MANUAL_MAXIMO:
        raise ReglaNegocioError(f'El número de factura es demasiado largo (máximo {CODIGO_MANUAL_MAXIMO} caracteres).')
    if Factura.objects.filter(categoria=categoria, numeracion=Factura.Numeracion.MANUAL, codigo__iexact=codigo).exists():
        raise ReglaNegocioError(f'Ya existe en {categoria.nombre} una factura con el número «{codigo}» (aunque esté anulada, un número no se reutiliza).')
    return codigo


def _modo_de_numeracion(manual):
    """(es_manual, fecha) según la fecha de la factura y la fecha de corte. Lo decide el servidor, no el usuario."""
    corte, hoy_ = fecha_corte_numeracion(), hoy()
    dada = (manual or {}).get('fecha')
    if dada is None:
        if hoy_ < corte:
            raise ReglaNegocioError(f'Hasta el {corte:%d/%m/%Y} el número se escribe a mano: escriba también la fecha de la factura.')
        return False, hoy_
    if dada > hoy_:
        raise ReglaNegocioError('La fecha de la factura no puede ser futura.')
    if dada >= corte:
        raise ReglaNegocioError(f'La fecha debe ser anterior al {corte:%d/%m/%Y}: desde ese día el sistema numera solo.')
    return True, dada


def _tomar_numero(categoria, anio):
    """Siguiente número automático de la tienda en ese año (se reinicia cada 1 de enero). Las manuales no pasan por aquí.

    Bloquea la fila (tienda, año) hasta el final de la transacción: dos conversiones simultáneas no toman el mismo número.
    """
    try:
        with transaction.atomic():  # si otra transacción creó la fila a la vez, el índice único lo rechaza y se reintenta
            ContadorFactura.objects.get_or_create(categoria=categoria, anio=anio)
    except IntegrityError:
        pass
    contador = ContadorFactura.objects.select_for_update().get(categoria=categoria, anio=anio)
    contador.ultimo_numero += 1
    contador.save(update_fields=['ultimo_numero'])
    return contador.ultimo_numero


def convertir(usuario, factura, manual=None):
    """Borrador -> factura. Número consecutivo por tienda, código, foto de la compra N.º y de la tasa; todo en una transacción.

    `manual` = {'codigo', 'fecha', 'tasa'}: se usa si la fecha de la factura es anterior a la fecha de corte (numeración manual:
    código libre, fecha original y tasa de ese día; no mueve el contador). Desde el corte numera solo y lo ignora.
    """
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
        es_manual, fecha = _modo_de_numeracion(manual)
        if es_manual:
            codigo = _codigo_manual(categoria, manual.get('codigo'))
            tasa, tasa_valor = resolver_tasa(fecha, manual.get('tasa'))
        else:
            tasa = tasa_vigente()  # lanza SinTasaError (ReglaNegocioError) si no hay tasa
            tasa_valor = tasa.valor
        estado = EstadoPedido.objects.filter(activo=True).order_by('orden', 'id').first()
        if estado is None:
            raise ReglaNegocioError('No hay ningún estado del pedido activo. Cree uno en Ajustes.')
        antes = foto(factura)
        if es_manual:
            factura.numeracion, factura.numero, factura.codigo = Factura.Numeracion.MANUAL, None, codigo
        else:
            numero = _tomar_numero(categoria, fecha.year)
            factura.numeracion, factura.numero, factura.anio = Factura.Numeracion.AUTOMATICA, numero, fecha.year
            factura.codigo = f'{categoria.prefijo}{numero:02d}'
        factura.fecha_factura = fecha
        factura.numero_compra = compras_del_cliente(factura.cliente, categoria) + 1 if categoria.cuenta_compras else None
        factura.tipo = Factura.Tipo.FACTURA
        factura.tasa, factura.tasa_valor = tasa, tasa_valor
        factura.total_bs = total_en_bs(factura.total, tasa_valor)
        factura.estado_pedido = estado
        factura.disponible_desde = hoy() if estado.cuenta_dias_guardado and not estado.es_final else None
        factura.emitida_en = timezone.now()
        recalcular_pago(factura, guardar=False)
        factura.save()
        _registrar_estado_inicial(usuario, factura, estado)
        nota = f'Numeración manual: {factura.codigo}, fecha {fecha.isoformat()}, tasa {tasa_valor}' if es_manual else ''
        registrar(usuario, Bitacora.Accion.EMITIR, factura, antes, foto(factura), nota)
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
        if factura.abonos.filter(anulado=False).exists():
            raise ReglaNegocioError('La factura tiene abonos vigentes: anúlelos primero y luego anule la factura.')
        antes = foto(factura)
        factura.anulada, factura.motivo_anulacion, factura.anulada_en = True, motivo[:255], timezone.now()
        factura.archivada, factura.archivada_en = False, None
        factura.save(update_fields=['anulada', 'motivo_anulacion', 'anulada_en', 'archivada', 'archivada_en', 'actualizada_en'])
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
        if estado.es_final or not estado.cuenta_dias_guardado:
            factura.disponible_desde = None
        elif factura.disponible_desde is None:
            factura.disponible_desde = hoy()
        factura.save(update_fields=['estado_pedido', 'disponible_desde', 'actualizada_en'])
        HistorialEstado.objects.create(factura=factura, estado_anterior=actual, estado_nuevo=estado, usuario=usuario,
                                       nota=(nota or '').strip()[:255])
        registrar(usuario, Bitacora.Accion.ESTADO, factura, antes, instantanea(factura), (nota or '').strip())
    return factura


def asignar_vendedora(usuario, factura, vendedora):
    """Reasigna una factura o borrador no anulado a una vendedora activa (permiso `facturas.asignar_factura`), con bitácora."""
    exigir(usuario, 'facturas.asignar_factura')
    if vendedora is None:
        raise ReglaNegocioError('Elija la vendedora a asignar.')
    if not vendedora.is_active:
        raise ReglaNegocioError('Esa vendedora está desactivada.')
    with transaction.atomic():
        factura = Factura.objects.select_for_update().get(pk=factura.pk)
        if factura.anulada:
            raise ReglaNegocioError('Una factura anulada no se puede reasignar.')
        if factura.asignada_a_id == vendedora.pk:
            return factura
        antes = instantanea(factura)
        factura.asignada_a = vendedora
        factura.save(update_fields=['asignada_a', 'actualizada_en'])
        nombre = vendedora.get_full_name() or vendedora.username
        registrar(usuario, Bitacora.Accion.EDITAR, factura, antes, instantanea(factura), f'Asignada a {nombre}')
    return factura


def archivar(usuario, factura):
    """Archiva manualmente una factura aprobada/emitida o pagada (no borrador ni anulada). Permiso `facturas.archivar_factura`."""
    exigir(usuario, 'facturas.archivar_factura')
    with transaction.atomic():
        factura = Factura.objects.select_for_update().get(pk=factura.pk)
        if not factura.es_emitida:
            raise ReglaNegocioError('Solo se archivan facturas aprobadas (convierta primero el borrador).')
        if factura.anulada:
            raise ReglaNegocioError('Una factura anulada no se archiva.')
        if factura.archivada:
            return factura
        antes = instantanea(factura)
        factura.archivada = True
        factura.archivada_en = timezone.now()
        factura.save(update_fields=['archivada', 'archivada_en', 'actualizada_en'])
        registrar(usuario, Bitacora.Accion.EDITAR, factura, antes, instantanea(factura), 'Factura archivada')
    return factura


def desarchivar(usuario, factura):
    """Saca una factura del archivo para volver a mostrarla en la lista activa. Permiso `facturas.archivar_factura`."""
    exigir(usuario, 'facturas.archivar_factura')
    with transaction.atomic():
        factura = Factura.objects.select_for_update().get(pk=factura.pk)
        if not factura.archivada:
            return factura
        antes = instantanea(factura)
        factura.archivada = False
        factura.archivada_en = None
        factura.save(update_fields=['archivada', 'archivada_en', 'actualizada_en'])
        registrar(usuario, Bitacora.Accion.EDITAR, factura, antes, instantanea(factura), 'Factura desarchivada')
    return factura


# --- Abonos ---------------------------------------------------------------------------------------
# Tolerancia de redondeo: un abono en Bs puede exceder el saldo hasta 0,01 $ (el cliente paga en Bs enteros);
# en ese caso se ajusta al saldo y la factura queda pagada. En dólares no hay tolerancia.
TOLERANCIA_REDONDEO = CENT


def formas_para(moneda):
    """Formas de pago activas compatibles con la moneda ('USD' | 'VES'): la de la forma es esa o «ambas»."""
    codigo = {'USD': FormaPago.Moneda.USD, 'VES': FormaPago.Moneda.VES}.get(moneda)
    if codigo is None:
        return FormaPago.objects.none()
    return FormaPago.objects.filter(activo=True, moneda__in=[codigo, FormaPago.Moneda.AMBAS]).order_by('nombre')


def equivalente_usd(moneda, monto):
    """(monto_usd, tasa|None) de un monto en su moneda. En Bs usa la tasa vigente de hoy; sin tasa lanza SinTasaError."""
    if moneda == Abono.Moneda.USD:
        return cuantizar(monto), None
    tasa = tasa_vigente()
    return cuantizar(Decimal(monto) / tasa.valor), tasa


def equivalente_abono(factura, moneda, monto, fecha=None, tasa_texto=None):
    """(monto_usd, tasa|None, tasa_valor|None, fecha) de un abono.

    Factura automática: fecha de hoy y tasa vigente (como siempre). Factura manual: la fecha original del abono
    (por defecto hoy; no futura ni anterior a la factura) y, si es en Bs, la tasa de ese día (propuesta o escrita).
    """
    if not factura.es_manual:
        monto_usd, tasa = equivalente_usd(moneda, monto)
        return monto_usd, tasa, (tasa.valor if tasa else None), hoy()
    fecha = fecha or hoy()
    if fecha > hoy():
        raise ReglaNegocioError('La fecha del abono no puede ser futura.')
    if factura.fecha_factura and fecha < factura.fecha_factura:
        raise ReglaNegocioError(f'La fecha del abono no puede ser anterior a la de la factura ({factura.fecha_factura:%d/%m/%Y}).')
    if moneda == Abono.Moneda.USD:
        return cuantizar(monto), None, None, fecha
    tasa, valor = resolver_tasa(fecha, tasa_texto)
    return cuantizar(Decimal(monto) / valor), tasa, valor, fecha


def _validar_monto(moneda, monto):
    if moneda not in Abono.Moneda.values:
        raise ReglaNegocioError('Elija la moneda del abono.')
    if not isinstance(monto, Decimal) or not monto.is_finite() or monto <= 0:
        raise ReglaNegocioError('El monto del abono debe ser mayor que cero.')
    if cuantizar(monto) <= 0:
        raise ReglaNegocioError('El monto del abono debe ser mayor que cero.')
    if monto > MAXIMO:
        raise ReglaNegocioError('El monto es demasiado grande.')
    return cuantizar(monto)


def registrar_abono(usuario, factura, datos):
    """datos: moneda ('USD'|'VES'), monto (Decimal), forma_pago (FormaPago), referencia. Todo en una transacción con la factura bloqueada."""
    exigir(usuario, 'facturas.registrar_abono')
    moneda, forma = datos.get('moneda'), datos.get('forma_pago')
    monto = _validar_monto(moneda, datos.get('monto'))
    with transaction.atomic():
        factura = Factura.objects.select_for_update().get(pk=factura.pk)
        if not factura.es_emitida:
            raise ReglaNegocioError('Solo las facturas emitidas reciben abonos. Convierta el borrador primero.')
        if factura.anulada:
            raise ReglaNegocioError('La factura está anulada: no recibe abonos.')
        recalcular_pago(factura, guardar=False)
        if factura.saldo <= 0:
            raise ReglaNegocioError('La factura ya está pagada: no tiene saldo.')
        if forma is None:
            raise ReglaNegocioError('Elija la forma de pago.')
        if not forma.activo:
            raise ReglaNegocioError('Esa forma de pago está desactivada.')
        if forma.moneda not in (FormaPago.Moneda.AMBAS, moneda.lower()):
            raise ReglaNegocioError(f'«{forma.nombre}» no se usa para pagos en {Abono.Moneda(moneda).label}.')
        referencia = (datos.get('referencia') or '').strip()
        if forma.pide_referencia and not referencia:
            raise ReglaNegocioError(f'Escriba el número de referencia: «{forma.nombre}» lo exige.')
        if len(referencia) > 60:
            raise ReglaNegocioError('La referencia es demasiado larga (máximo 60 caracteres).')
        monto_usd, tasa, tasa_valor, fecha = equivalente_abono(factura, moneda, monto, datos.get('fecha'), datos.get('tasa'))
        if monto_usd <= 0:
            raise ReglaNegocioError('El monto es tan pequeño que equivale a 0,00 $.')
        if monto_usd > factura.saldo:
            if moneda == Abono.Moneda.VES and monto_usd - factura.saldo <= TOLERANCIA_REDONDEO:
                monto_usd = factura.saldo
            else:
                raise ReglaNegocioError(f'El abono ({monto_usd} $) es mayor que el saldo de la factura ({factura.saldo} $).')
        abono = Abono.objects.create(
            factura=factura, fecha=fecha, moneda=moneda, monto_moneda=monto, tasa=tasa,
            tasa_valor=tasa_valor, monto_usd=monto_usd, forma_pago=forma, referencia=referencia,
            registrado_por=usuario)
        recalcular_pago(factura)
        registrar(usuario, Bitacora.Accion.CREAR, abono, None, instantanea(abono))
    return abono


def anular_abono(usuario, abono, motivo):
    """Anula un abono (permiso anular_abono) con motivo obligatorio y recalcula la factura. Nada se borra."""
    exigir(usuario, 'facturas.anular_abono')
    motivo = (motivo or '').strip()
    if not motivo:
        raise ReglaNegocioError('Debe escribir el motivo de la anulación.')
    with transaction.atomic():
        factura = Factura.objects.select_for_update().get(pk=abono.factura_id)
        abono = Abono.objects.get(pk=abono.pk)
        if abono.anulado:
            raise ReglaNegocioError('Ese abono ya está anulado.')
        antes = instantanea(abono)
        abono.anulado, abono.motivo_anulacion = True, motivo[:255]
        abono.save(update_fields=['anulado', 'motivo_anulacion'])
        recalcular_pago(factura)
        registrar(usuario, Bitacora.Accion.ANULAR, abono, antes, instantanea(abono), motivo)
    return abono
