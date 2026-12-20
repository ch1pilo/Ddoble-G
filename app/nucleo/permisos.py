"""Control de acceso en el backend: sin sesión va al login; sin permiso, 403."""
from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def permiso_requerido(*permisos):
    """Exige estar autenticado y tener TODOS los permisos (formato 'app.codename')."""
    def decorador(vista):
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not request.user.is_active or not request.user.has_perms(permisos):
                raise PermissionDenied('No tiene permiso para esta pantalla.')
            return vista(request, *args, **kwargs)
        return envoltura
    return decorador
