from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Factura(models.Model):
    """Borrador o factura emitida. Un borrador no tiene número; al convertirlo recibe número, código y fotos de la tasa."""

    class Tipo(models.TextChoices):
        BORRADOR = 'borrador', 'Borrador'
        FACTURA = 'factura', 'Factura'

    class Numeracion(models.TextChoices):
        AUTOMATICA = 'automatica', 'Automática'
        MANUAL = 'manual', 'Manual'

    class DescuentoTipo(models.TextChoices):
        PORCENTAJE = 'porcentaje', 'Porcentaje %'
        MONTO = 'monto', 'Monto $'

    class EstadoPago(models.TextChoices):
        PENDIENTE = 'pendiente', 'Pendiente'
        PARCIAL = 'parcial', 'Parcialmente pagado'
        PAGADO = 'pagado', 'Pagado'

    cliente = models.ForeignKey('clientes.Cliente', on_delete=models.PROTECT, related_name='facturas')
    categoria = models.ForeignKey('catalogos.Categoria', on_delete=models.PROTECT, related_name='facturas', verbose_name='tienda')
    tipo = models.CharField(max_length=8, choices=Tipo.choices, default=Tipo.BORRADOR)
    numero = models.PositiveIntegerField(null=True, blank=True, editable=False)
    # año de la fecha de la factura (solo automáticas): el número se reinicia cada 1 de enero, por tienda
    anio = models.PositiveSmallIntegerField(null=True, blank=True, editable=False)
    codigo = models.CharField(max_length=30, blank=True, editable=False)
    # automática: numero + codigo (S01) los pone el sistema; manual: numero queda vacío y codigo es el texto libre de la dueña
    numeracion = models.CharField(max_length=10, choices=Numeracion.choices, default=Numeracion.AUTOMATICA, editable=False)
    # fecha real de la factura (hoy al convertir si es automática; la original si es manual). Nunca se edita.
    fecha_factura = models.DateField(null=True, blank=True, editable=False)
    numero_compra = models.PositiveIntegerField(null=True, blank=True, editable=False)

    descuento_tipo = models.CharField(max_length=10, choices=DescuentoTipo.choices, default=DescuentoTipo.PORCENTAJE)
    descuento_valor = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))
    descuento_monto = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))
    envio = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))
    total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))

    tasa = models.ForeignKey('tasas.TasaCambio', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    tasa_valor = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    total_bs = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)

    pagado = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))
    saldo = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))
    estado_pago = models.CharField(max_length=10, choices=EstadoPago.choices, default=EstadoPago.PENDIENTE)
    estado_pedido = models.ForeignKey('catalogos.EstadoPedido', null=True, blank=True, on_delete=models.PROTECT, related_name='facturas')
    # día en que el pedido llegó (pasó por primera vez a un estado que cuenta días guardado); se limpia si pasa a estado final
    disponible_desde = models.DateField(null=True, blank=True, editable=False)

    archivada = models.BooleanField(default=False)
    archivada_en = models.DateTimeField(null=True, blank=True)

    anulada = models.BooleanField(default=False)
    motivo_anulacion = models.CharField(max_length=255, blank=True)
    anulada_en = models.DateTimeField(null=True, blank=True)

    creada_en = models.DateTimeField(auto_now_add=True)
    emitida_en = models.DateTimeField(null=True, blank=True)
    actualizada_en = models.DateTimeField(auto_now=True)
    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    asignada_a = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                   related_name='facturas_asignadas', verbose_name='vendedora asignada')

    class Meta:
        ordering = ['-creada_en', '-id']
        constraints = [
            models.UniqueConstraint(fields=['categoria', 'anio', 'numero'], name='factura_numero_unico_por_tienda_y_anio'),
            models.CheckConstraint(condition=Q(total__gte=0), name='factura_total_no_negativo'),
            models.CheckConstraint(condition=Q(subtotal__gte=0), name='factura_subtotal_no_negativo'),
            models.CheckConstraint(condition=Q(envio__gte=0), name='factura_envio_no_negativo'),
            models.CheckConstraint(condition=Q(descuento_monto__gte=0), name='factura_descuento_no_negativo'),
            models.CheckConstraint(condition=Q(pagado__gte=0) & Q(saldo__gte=0), name='factura_pago_no_negativo'),
            # emitida: automática con número, o manual con código escrito (MySQL no tiene índices únicos parciales:
            # la unicidad del código manual por tienda la valida el servicio con la tienda bloqueada)
            models.CheckConstraint(
                condition=Q(tipo='borrador') | Q(numeracion='automatica', numero__isnull=False) | (Q(numeracion='manual') & ~Q(codigo='')),
                name='factura_emitida_tiene_numero'),
        ]
        indexes = [models.Index(fields=['tipo', 'anulada']), models.Index(fields=['tipo', 'archivada']),
                   models.Index(fields=['cliente', 'categoria']), models.Index(fields=['asignada_a'])]
        permissions = [
            ('convertir_factura', 'Puede convertir un borrador en factura'),
            ('cambiar_estado', 'Puede cambiar el estado del pedido'),
            ('anular_factura', 'Puede anular facturas'),
            ('registrar_abono', 'Puede registrar abonos'),
            ('anular_abono', 'Puede anular abonos'),
            ('generar_comprobante', 'Puede generar y compartir comprobantes'),
            ('ver_total_por_cobrar', 'Puede ver el monto total por cobrar'),
            ('asignar_factura', 'Puede asignar facturas y cobros a vendedoras'),
            ('archivar_factura', 'Puede archivar y desarchivar facturas'),
        ]

    def __str__(self):
        return self.codigo or f'Borrador {self.pk}'

    @property
    def codigo_con_anio(self):
        """«S01 · 2027» para el detalle y el comprobante (el código solo se repite de un año a otro). Manual: el texto libre."""
        return f'{self.codigo} · {self.anio}' if self.anio and self.codigo else self.codigo

    @property
    def codigo_lista(self):
        """El código en las listas: con el año solo cuando no es el actual (ya van agrupadas por mes)."""
        if self.anio and self.codigo and self.anio != timezone.localdate().year:
            return f'{self.codigo} · {self.anio}'
        return self.codigo

    @property
    def es_borrador(self):
        return self.tipo == self.Tipo.BORRADOR

    @property
    def es_emitida(self):
        return self.tipo == self.Tipo.FACTURA

    @property
    def fecha(self):
        """Fecha (date) de la factura: la original; la de un borrador es el día en que se creó."""
        return self.fecha_factura or timezone.localtime(self.creada_en).date()

    @property
    def es_manual(self):
        return self.numeracion == self.Numeracion.MANUAL

    @property
    def con_saldo(self):
        return self.es_emitida and not self.anulada and self.saldo > 0

    @property
    def nombre_asignada(self):
        if not self.asignada_a_id:
            return ''
        return self.asignada_a.get_full_name() or self.asignada_a.username

    @property
    def dias_guardada(self):
        """Día de guardado desde que el pedido llegó (hoy = día 1). None si no está en un estado que cuenta días."""
        if (not self.es_emitida or self.anulada or not self.disponible_desde
                or not self.estado_pedido_id or not self.estado_pedido.cuenta_dias_guardado or self.estado_pedido.es_final):
            return None
        return max((timezone.localdate() - self.disponible_desde).days + 1, 1)

    @property
    def aviso_guardado(self):
        """Información del contador de 15 días y alertas a los 10, 13 y 15 días (o vencida). None si no aplica."""
        dias = self.dias_guardada
        if dias is None:
            return None
        if dias > 15:
            return {'dias': dias, 'nivel': 'critico', 'etiqueta': f'Prórroga vencida ({dias} días)',
                    'mensaje': f'Prórroga vencida: esta factura lleva {dias} días guardada.'}
        if dias == 15:
            return {'dias': dias, 'nivel': 'critico', 'etiqueta': 'Día 15/15 · Último día de prórroga',
                    'mensaje': 'Último día de prórroga: esta factura cumple 15 días guardada.'}
        if dias >= 13:
            return {'dias': dias, 'nivel': 'alto', 'etiqueta': f'Día {dias}/15 · {dias} días guardada',
                    'mensaje': f'Esta factura ya lleva {dias} días guardada.'}
        if dias >= 10:
            return {'dias': dias, 'nivel': 'medio', 'etiqueta': f'Día {dias}/15 · {dias} días guardada',
                    'mensaje': f'Esta factura ya lleva {dias} días guardada.'}
        return {'dias': dias, 'nivel': 'normal', 'etiqueta': f'Día {dias} de 15', 'mensaje': ''}


class ItemFactura(models.Model):
    factura = models.ForeignKey(Factura, on_delete=models.CASCADE, related_name='items')
    descripcion = models.CharField(max_length=200)
    cantidad = models.PositiveIntegerField()
    precio_unitario = models.DecimalField(max_digits=12, decimal_places=2)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ['id']
        constraints = [
            models.CheckConstraint(condition=Q(cantidad__gt=0), name='item_cantidad_positiva'),
            models.CheckConstraint(condition=Q(precio_unitario__gte=0), name='item_precio_no_negativo'),
            models.CheckConstraint(condition=Q(subtotal__gte=0), name='item_subtotal_no_negativo'),
        ]

    def __str__(self):
        return f'{self.cantidad} × {self.descripcion}'


class HistorialEstado(models.Model):
    """Cada cambio del estado del pedido de una factura emitida (el primero es el de la creación)."""
    factura = models.ForeignKey(Factura, on_delete=models.PROTECT, related_name='historial')
    estado_anterior = models.ForeignKey('catalogos.EstadoPedido', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    estado_nuevo = models.ForeignKey('catalogos.EstadoPedido', on_delete=models.PROTECT, related_name='+')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    fecha = models.DateTimeField(auto_now_add=True)
    nota = models.CharField(max_length=255, blank=True)

    class Meta:
        verbose_name = 'historial de estado'
        verbose_name_plural = 'historial de estados'
        ordering = ['-fecha', '-id']

    def __str__(self):
        return f'{self.factura}: {self.estado_anterior} → {self.estado_nuevo}'


class Abono(models.Model):
    """Pago parcial o total de una factura emitida. Si es en Bs se guarda la tasa del día del abono. Nunca se borra: se anula con motivo."""

    class Moneda(models.TextChoices):
        USD = 'USD', 'Dólares ($)'
        VES = 'VES', 'Bolívares (Bs)'

    factura = models.ForeignKey(Factura, on_delete=models.PROTECT, related_name='abonos')
    fecha = models.DateField()
    moneda = models.CharField(max_length=3, choices=Moneda.choices)
    monto_moneda = models.DecimalField('monto en su moneda', max_digits=16, decimal_places=2)
    tasa = models.ForeignKey('tasas.TasaCambio', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    tasa_valor = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    monto_usd = models.DecimalField('monto en $ (lo que descuenta del saldo)', max_digits=12, decimal_places=2)
    forma_pago = models.ForeignKey('catalogos.FormaPago', on_delete=models.PROTECT, related_name='abonos')
    referencia = models.CharField(max_length=60, blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    anulado = models.BooleanField(default=False)
    motivo_anulacion = models.CharField(max_length=255, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['fecha', 'id']
        constraints = [
            models.CheckConstraint(condition=Q(monto_moneda__gt=0), name='abono_monto_moneda_positivo'),
            models.CheckConstraint(condition=Q(monto_usd__gt=0), name='abono_monto_usd_positivo'),
            models.CheckConstraint(condition=Q(moneda='USD') | Q(tasa_valor__isnull=False), name='abono_en_bs_guarda_la_tasa'),
        ]
        indexes = [models.Index(fields=['factura', 'anulado'])]

    def __str__(self):
        return f'Abono {self.monto_usd} $ a {self.factura}'
