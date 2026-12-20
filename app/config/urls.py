from django.conf import settings
from django.conf.urls.static import static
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

# Los archivos subidos (logo de la tienda) se sirven aquí solo en desarrollo; en producción los sirve el servidor web.
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
