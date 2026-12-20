from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse

from .contexto import PERMISOS_AJUSTES
from .permisos import permiso_requerido

DESTINOS_INICIO = [('facturas.view_factura', 'facturas:lista'), ('clientes.view_cliente', 'clientes:lista'),
                   ('tasas.view_tasacambio', 'tasas:tasa')]


def prohibido(request, exception=None):
    return render(request, '403.html', status=403)


def inicio(request):
    """Lleva a la primera pantalla a la que el usuario tiene acceso."""
    if not request.user.is_authenticated:
        return redirect_to_login(reverse('inicio'))
    for permiso, destino in DESTINOS_INICIO:
        if request.user.has_perm(permiso):
            return redirect(destino)
    if any(request.user.has_perm(p) for p in PERMISOS_AJUSTES):
        return redirect('ajustes:menu')
    raise PermissionDenied('Su usuario no tiene permisos asignados.')
