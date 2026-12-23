from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone


class Pais(models.Model):
    nombre = models.CharField(max_length=60, unique=True)
    codigo = models.CharField('código', max_length=6, unique=True,
                              validators=[RegexValidator(r'^\+\d{1,4}$', 'Escriba el código con + y números, por ejemplo +58.')])
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'país'
        verbose_name_plural = 'países'
        ordering = ['nombre']

    def __str__(self):
        return f'{self.nombre} ({self.codigo})'


class PrefijoTelefono(models.Model):
    class Tipo(models.TextChoices):
        MOVIL = 'movil', 'Móvil'
        FIJO = 'fijo', 'Fijo'

    pais = models.ForeignKey(Pais, on_delete=models.PROTECT, related_name='prefijos')
    codigo = models.CharField('código', max_length=6, validators=[RegexValidator(r'^\d{2,5}$', 'El prefijo solo lleva números.')])
    tipo = models.CharField(max_length=5, choices=Tipo.choices, default=Tipo.MOVIL)
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'prefijo telefónico'
        verbose_name_plural = 'prefijos telefónicos'
        ordering = ['pais__nombre', 'codigo']
        constraints = [models.UniqueConstraint(fields=['pais', 'codigo'], name='prefijo_unico_por_pais',
                                               violation_error_message='Ese prefijo ya existe en ese país.')]

    def __str__(self):
        return f'{self.pais.codigo} {self.codigo}'


class Zona(models.Model):
    class Modalidad(models.TextChoices):
        RETIRO = 'retiro', 'Retiro en tienda'
        ENVIO = 'envio', 'Envío'

    nombre = models.CharField(max_length=80, unique=True)
    modalidad = models.CharField(max_length=6, choices=Modalidad.choices)
    activo = models.BooleanField(default=True)
    motivo_desactivacion = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class Categoria(models.Model):
    nombre = models.CharField(max_length=80, unique=True)
    prefijo = models.CharField(max_length=3, unique=True, validators=[RegexValidator(r'^[A-Za-z]{1,3}$', 'Use de 1 a 3 letras.')])
    cuenta_compras = models.BooleanField('cuenta compras', default=False,
                                         help_text='Si está activo, la factura muestra «N.ª compra» del cliente.')
    activo = models.BooleanField(default=True)
    motivo_desactivacion = models.CharField(max_length=255, blank=True)

    class Meta:
        verbose_name = 'tienda'
        verbose_name_plural = 'tiendas'
        ordering = ['nombre']

    def tiene_facturas_emitidas(self):
        return bool(self.pk) and self.facturas.filter(tipo='factura').exists()

    def save(self, *args, **kwargs):
        self.prefijo = (self.prefijo or '').strip().upper()
        if self.pk:
            previo = type(self).objects.filter(pk=self.pk).values_list('prefijo', flat=True).first()
            if previo and previo != self.prefijo and self.tiene_facturas_emitidas():
                raise ValidationError('El prefijo no se puede cambiar: la tienda ya tiene facturas emitidas.')
        super().save(*args, **kwargs)

    def ultimo_del_anio(self, anio):
        """Último número automático usado en la tienda ese año (0 si todavía no hay)."""
        return self.contadores.filter(anio=anio).values_list('ultimo_numero', flat=True).first() or 0

    def proximo_codigo(self, anio):
        return f'{self.prefijo}{self.ultimo_del_anio(anio) + 1:02d}'

    @property
    def numeracion_del_anio(self):
        """Texto de la pantalla Tiendas: última y próxima factura del AÑO EN CURSO (cada 1 de enero se reinicia)."""
        anio = timezone.localdate().year
        ultimo = self.ultimo_del_anio(anio)
        if not ultimo:
            return f'Aún no hay facturas en {anio} · próxima {self.proximo_codigo(anio)}'
        return f'Última de {anio}: {self.prefijo}{ultimo:02d} · próxima {self.proximo_codigo(anio)}'

    def __str__(self):
        return f'{self.nombre} ({self.prefijo})'


class ContadorFactura(models.Model):
    """Último número automático usado por tienda y año. Lo mueve el sistema al convertir (con la fila bloqueada); nunca se edita."""
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, related_name='contadores')
    anio = models.PositiveSmallIntegerField()
    ultimo_numero = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = 'contador de facturas'
        verbose_name_plural = 'contadores de facturas'
        constraints = [models.UniqueConstraint(fields=['categoria', 'anio'], name='contador_unico_por_tienda_y_anio')]

    def __str__(self):
        return f'{self.categoria.prefijo} {self.anio}: {self.ultimo_numero}'


class EstadoPedido(models.Model):
    nombre = models.CharField(max_length=80, unique=True)
    orden = models.PositiveSmallIntegerField(default=1)
    es_final = models.BooleanField('es final', default=False)
    cuenta_dias_guardado = models.BooleanField('cuenta días guardado (aviso de 15 días)', default=False)
    activo = models.BooleanField(default=True)
    motivo_desactivacion = models.CharField(max_length=255, blank=True)

    class Meta:
        verbose_name = 'estado del pedido'
        verbose_name_plural = 'estados del pedido'
        ordering = ['orden', 'id']

    def __str__(self):
        return self.nombre


class FormaPago(models.Model):
    class Moneda(models.TextChoices):
        USD = 'usd', 'Dólares ($)'
        VES = 'ves', 'Bolívares (Bs)'
        AMBAS = 'ambas', 'Ambas'

    nombre = models.CharField(max_length=60, unique=True)
    moneda = models.CharField(max_length=5, choices=Moneda.choices, default=Moneda.AMBAS)
    pide_referencia = models.BooleanField('pide número de referencia', default=False)
    activo = models.BooleanField(default=True)
    motivo_desactivacion = models.CharField(max_length=255, blank=True)

    class Meta:
        verbose_name = 'forma de pago'
        verbose_name_plural = 'formas de pago'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class EscalaDescuento(models.Model):
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, related_name='escalas')
    desde_compra = models.PositiveSmallIntegerField('desde la compra n.º', validators=[MinValueValidator(1)])
    porcentaje = models.DecimalField(max_digits=5, decimal_places=2,
                                     validators=[MinValueValidator(Decimal('0.01')), MaxValueValidator(Decimal('100'))])
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'escala de descuento'
        verbose_name_plural = 'escalas de descuento'
        ordering = ['categoria__nombre', 'desde_compra']
        constraints = [models.UniqueConstraint(fields=['categoria', 'desde_compra'], name='escala_unica_por_compra',
                                               violation_error_message='Esa categoría ya tiene una escala desde esa compra.')]

    def __str__(self):
        return f'{self.categoria.nombre}: desde la compra {self.desde_compra} = {self.porcentaje}%'


class Configuracion(models.Model):
    clave = models.CharField(max_length=60, unique=True)
    valor = models.CharField(max_length=255, blank=True)

    class Meta:
        verbose_name = 'configuración'
        verbose_name_plural = 'configuraciones'
        ordering = ['clave']
        permissions = [('gestionar_ajustes', 'Puede entrar a Ajustes y editar los catálogos')]

    def __str__(self):
        return f'{self.clave} = {self.valor}'

    @classmethod
    def obtener(cls, clave, defecto=''):
        valor = cls.objects.filter(clave=clave).values_list('valor', flat=True).first()
        return defecto if valor is None else valor
