from django.urls import include, path

from bitacora import views as views_bitacora

from . import views, views_estados

app_name = 'ajustes'
urlpatterns = [
    path('', views.menu, name='menu'),
    path('comprobante/', views.comprobante, name='comprobante'),
    path('bitacora/', views_bitacora.lista, name='bitacora'),
    path('usuarios/', include('cuentas.urls_usuarios')),
    path('grupos/', include('cuentas.urls_grupos')),
    path('estados/', views_estados.estados, name='estados'),
    path('estados/nuevo/', views_estados.nuevo, name='estado_nuevo'),
    path('estados/<int:pk>/editar/', views_estados.editar, name='estado_editar'),
    path('estados/<int:pk>/mover/<str:direccion>/', views_estados.mover, name='estado_mover'),
    path('estados/<int:pk>/desactivar/', views_estados.desactivar, name='estado_desactivar'),
    path('estados/<int:pk>/activar/', views_estados.activar, name='estado_activar'),
    path('<slug:slug>/', views.lista, name='lista'),
    path('<slug:slug>/nuevo/', views.editar, name='nuevo'),
    path('<slug:slug>/<int:pk>/editar/', views.editar, name='editar'),
    path('<slug:slug>/<int:pk>/desactivar/', views.desactivar, name='desactivar'),
    path('<slug:slug>/<int:pk>/activar/', views.activar, name='activar'),
]
