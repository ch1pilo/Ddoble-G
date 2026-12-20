from django.contrib.auth.models import Group
from django.db import models


class EstadoGrupo(models.Model):
    """Un grupo sin fila aquí está activo. Al desactivarlo, sus usuarios pierden los permisos que daba."""
    grupo = models.OneToOneField(Group, on_delete=models.CASCADE, related_name='estado')
    activo = models.BooleanField(default=True)
    motivo_desactivacion = models.CharField(max_length=255, blank=True)

    class Meta:
        verbose_name = 'estado de grupo'
        verbose_name_plural = 'estados de grupo'
        permissions = [('gestionar_grupos', 'Puede crear grupos y asignar permisos')]

    def __str__(self):
        return f'{self.grupo.name}: {"activo" if self.activo else "inactivo"}'
