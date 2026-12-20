from django.shortcuts import redirect
from django.urls import include, path

handler403 = 'nucleo.views.prohibido'

urlpatterns = [
    path('', lambda request: redirect('facturas:lista'), name='inicio'),
    path('', include('cuentas.urls')),
    path('facturas/', include('nucleo.urls_facturas')),
    path('clientes/', include('clientes.urls')),
    path('tasa/', include('tasas.urls')),
    path('ajustes/', include('catalogos.urls')),
]
