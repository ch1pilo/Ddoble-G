from django.urls import path

from . import views

urlpatterns = [
    path('', views.grupos, name='grupos'),
    path('nuevo/', views.grupo_nuevo, name='grupo_nuevo'),
    path('<int:pk>/', views.grupo_editar, name='grupo_editar'),
    path('<int:pk>/desactivar/', views.grupo_desactivar, name='grupo_desactivar'),
    path('<int:pk>/activar/', views.grupo_activar, name='grupo_activar'),
]
