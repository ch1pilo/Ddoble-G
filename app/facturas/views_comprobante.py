from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from nucleo.permisos import permiso_requerido

from . import comprobante
from .models import Factura


@permiso_requerido('facturas.generar_comprobante')
def ver(request, pk):
    factura = get_object_or_404(Factura.objects.select_related('cliente__prefijo_telefono__pais', 'categoria'), pk=pk)
    if not comprobante.comprobante_disponible(factura):
        messages.error(request, 'Una factura anulada no tiene comprobante.')
        return redirect('facturas:detalle', pk=pk)
    return render(request, 'facturas/comprobante.html', {'seccion': 'facturas', **comprobante.datos(factura)})
