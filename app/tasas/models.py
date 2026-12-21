from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from decimal import Decimal


class TasaCambio(models.Model):
    class Fuente(models.TextChoices):
        BCV_USD = 'bcv_usd', 'BCV dólar'
        BCV_EUR = 'bcv_eur', 'BCV euro'
        PROPIA = 'propia', 'Tasa propia'

    fuente = models.CharField(max_length=8, choices=Fuente.choices)
    valor = models.DecimalField('Bs por 1 $', max_digits=14, decimal_places=4, validators=[MinValueValidator(Decimal('0.0001'))])
    fecha = models.DateField()
    consultada = models.DateTimeField()
    registrada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')

    class Meta:
        verbose_name = 'tasa de cambio'
        verbose_name_plural = 'tasas de cambio'
        ordering = ['-consultada', '-id']
        indexes = [models.Index(fields=['fuente', '-consultada'])]
        permissions = [
            ('actualizar_tasa', 'Puede actualizar la tasa BCV'),
            ('registrar_tasa_propia', 'Puede registrar una tasa propia'),
            ('cambiar_fuente_tasa', 'Puede cambiar la fuente de la tasa'),
        ]

    @property
    def etiqueta_tasa(self):
        """'Tasa propia' o 'Tasa BCV dólar': la fuente ya lleva la palabra Tasa solo si es propia."""
        nombre = self.get_fuente_display()
        return nombre if nombre.startswith('Tasa') else f'Tasa {nombre}'

    def __str__(self):
        return f'{self.get_fuente_display()} {self.valor} ({self.fecha})'
