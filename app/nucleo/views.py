from django.shortcuts import render

from .permisos import permiso_requerido


def prohibido(request, exception=None):
    return render(request, '403.html', status=403)


@permiso_requerido('clientes.view_cliente')
def facturas_vacia(request):
    return render(request, 'facturas/vacio.html', {'seccion': 'facturas'})
