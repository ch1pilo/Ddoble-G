from django.urls import path

from . import views

app_name = 'clientes'
urlpatterns = [
    path('', views.lista, name='lista'),
    path('nuevo/', views.nuevo, name='nuevo'),
    path('nuevo-desde-factura/', views.nuevo_desde_factura, name='nuevo_desde_factura'),
    path('prefijos/', views.prefijos, name='prefijos'),
    path('vista-previa/', views.vista_previa, name='vista_previa'),
    path('zona-modalidad/', views.zona_modalidad, name='zona_modalidad'),
    path('<int:pk>/', views.ficha, name='ficha'),
    path('<int:pk>/editar/', views.editar, name='editar'),
    path('<int:pk>/desactivar/', views.desactivar, name='desactivar'),
    path('<int:pk>/activar/', views.activar, name='activar'),
]
