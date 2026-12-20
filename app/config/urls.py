from django.urls import include, path

from nucleo import views

handler403 = 'nucleo.views.prohibido'

urlpatterns = [
    path('', views.inicio, name='inicio'),
    path('', include('cuentas.urls')),
    path('facturas/', include('facturas.urls')),
    path('clientes/', include('clientes.urls')),
    path('tasa/', include('tasas.urls')),
    path('ajustes/', include('catalogos.urls')),
]
