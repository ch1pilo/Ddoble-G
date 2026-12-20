from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import Permission
from django.db.models import Q


class GruposActivosBackend(ModelBackend):
    """Igual que ModelBackend, pero los permisos de un grupo desactivado no cuentan (regla en el backend)."""

    def _get_group_permissions(self, user_obj):
        return Permission.objects.filter(
            Q(group__user=user_obj) & (Q(group__estado__isnull=True) | Q(group__estado__activo=True)))
