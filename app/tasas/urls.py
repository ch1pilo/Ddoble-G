from django.urls import path

from . import views

app_name = 'tasas'
urlpatterns = [
    path('', views.tasa, name='tasa'),
    path('actualizar/', views.actualizar, name='actualizar'),
    path('fuente/', views.fuente, name='fuente'),
    path('propia/', views.propia, name='propia'),
]
