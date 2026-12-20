import re

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models

MENSAJE_7_DIGITOS = 'El número debe tener 7 dígitos.'


class Cliente(models.Model):
    nombre = models.CharField(max_length=80)
    apellido = models.CharField(max_length=80)
    prefijo_telefono = models.ForeignKey('catalogos.PrefijoTelefono', on_delete=models.PROTECT, related_name='clientes',
                                         verbose_name='prefijo')
    numero = models.CharField('número', max_length=7, validators=[RegexValidator(r'^\d{7}$', MENSAJE_7_DIGITOS)])
    zona = models.ForeignKey('catalogos.Zona', on_delete=models.PROTECT, related_name='clientes')
    activo = models.BooleanField(default=True)
    motivo_desactivacion = models.CharField(max_length=255, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['nombre', 'apellido']
        constraints = [models.UniqueConstraint(fields=['prefijo_telefono', 'numero'], name='cliente_telefono_unico')]
        permissions = [('desactivar_cliente', 'Puede desactivar y reactivar clientes')]

    def __str__(self):
        return f'{self.nombre} {self.apellido}'.strip()

    @property
    def nombre_completo(self):
        return str(self)

    @property
    def telefono(self):
        """«+58 424-6123456»."""
        p = self.prefijo_telefono
        return f'{p.pais.codigo} {p.codigo}-{self.numero}'

    @property
    def whatsapp(self):
        """«584246123456» (código de país sin +, prefijo y número)."""
        p = self.prefijo_telefono
        return f'{p.pais.codigo.lstrip("+")}{p.codigo}{self.numero}'

    # --- Validación en el modelo (no depende del formulario) ---
    def validate_unique(self, exclude=None):
        exclude = exclude or []
        if 'prefijo_telefono' not in exclude and 'numero' not in exclude and self.prefijo_telefono_id and self.numero:
            otro = Cliente.objects.filter(prefijo_telefono_id=self.prefijo_telefono_id, numero=self.numero)
            if self.pk:
                otro = otro.exclude(pk=self.pk)
            otro = otro.first()
            if otro:
                raise ValidationError({'numero': f'Este teléfono ya es de {otro}.'})

    def validate_constraints(self, exclude=None):
        """La única restricción es la del teléfono y ya la cubre validate_unique con un mensaje claro."""

    def clean(self):
        self.numero = re.sub(r'\s+', '', self.numero or '')
        if self.activo is False and not (self.motivo_desactivacion or '').strip():
            raise ValidationError({'motivo_desactivacion': 'Debe escribir el motivo para desactivar.'})
