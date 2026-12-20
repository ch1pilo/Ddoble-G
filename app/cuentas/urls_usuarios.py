from django.urls import path

from . import views

urlpatterns = [
    path('', views.usuarios, name='usuarios'),
    path('nuevo/', views.usuario_nuevo, name='usuario_nuevo'),
    path('<int:pk>/editar/', views.usuario_editar, name='usuario_editar'),
    path('<int:pk>/desactivar/', views.usuario_desactivar, name='usuario_desactivar'),
    path('<int:pk>/activar/', views.usuario_activar, name='usuario_activar'),
]
