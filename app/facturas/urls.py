from django.urls import path

from . import views, views_abonos, views_comprobante

app_name = 'facturas'
urlpatterns = [
    path('', views.lista, name='lista'),
    path('nueva/', views.nueva, name='nueva'),
    path('resumen/', views.recalcular, name='recalcular'),
    path('linea/agregar/', views.agregar_linea, name='agregar_linea'),
    path('linea/<int:indice>/quitar/', views.quitar_linea, name='quitar_linea'),
    path('manual/campos/', views.manual_campos, name='manual_campos'),
    path('clientes/buscar/', views.buscar_cliente, name='buscar_cliente'),
    path('clientes/elegir/', views.elegir_cliente, name='elegir_cliente'),
    path('<int:pk>/', views.detalle, name='detalle'),
    path('<int:pk>/editar/', views.editar, name='editar'),
    path('<int:pk>/convertir/', views.convertir, name='convertir'),
    path('<int:pk>/anular/', views.anular, name='anular'),
    path('<int:pk>/estado/', views.cambiar_estado, name='cambiar_estado'),
    path('<int:pk>/asignar/', views.asignar, name='asignar'),
    path('<int:pk>/archivar/', views.archivar, name='archivar'),
    path('<int:pk>/desarchivar/', views.desarchivar, name='desarchivar'),
    path('<int:pk>/comprobante/', views_comprobante.ver, name='comprobante'),
    path('<int:pk>/abono/', views_abonos.abono, name='abono'),
    path('<int:pk>/abono/vista/', views_abonos.abono_vista, name='abono_vista'),
    path('<int:pk>/abono/campos/', views_abonos.abono_campos, name='abono_campos'),
    path('<int:pk>/abonos/<int:abono_pk>/anular/', views_abonos.abono_anular, name='abono_anular'),
]
