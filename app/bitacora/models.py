from django.conf import settings
from django.db import models


class Bitacora(models.Model):
    """Rastro de todo cambio: quién, qué tabla, qué registro, antes y después."""

    class Accion(models.TextChoices):
        CREAR = 'crear', 'Crear'
        EDITAR = 'editar', 'Editar'
        DESACTIVAR = 'desactivar', 'Desactivar'
        ACTIVAR = 'activar', 'Activar'
        EMITIR = 'emitir', 'Convertir en factura'
        ANULAR = 'anular', 'Anular'
        ESTADO = 'estado', 'Cambiar estado'

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name='+')
    tabla = models.CharField(max_length=80)
    registro_id = models.PositiveBigIntegerField()
    accion = models.CharField(max_length=12, choices=Accion.choices)
    antes = models.JSONField(null=True, blank=True)
    despues = models.JSONField(null=True, blank=True)
    motivo = models.CharField(max_length=255, blank=True)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-id']
        indexes = [models.Index(fields=['tabla', 'registro_id'])]

    def __str__(self):
        return f'{self.fecha:%Y-%m-%d %H:%M} {self.usuario} {self.accion} {self.tabla}#{self.registro_id}'
