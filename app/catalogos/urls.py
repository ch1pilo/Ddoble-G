from django.urls import include, path

from . import views

app_name = 'ajustes'
urlpatterns = [
    path('', views.menu, name='menu'),
    path('comprobante/', views.comprobante, name='comprobante'),
    path('usuarios/', include('cuentas.urls_usuarios')),
    path('grupos/', include('cuentas.urls_grupos')),
    path('<slug:slug>/', views.lista, name='lista'),
    path('<slug:slug>/nuevo/', views.editar, name='nuevo'),
    path('<slug:slug>/<int:pk>/editar/', views.editar, name='editar'),
    path('<slug:slug>/<int:pk>/desactivar/', views.desactivar, name='desactivar'),
    path('<slug:slug>/<int:pk>/activar/', views.activar, name='activar'),
]
