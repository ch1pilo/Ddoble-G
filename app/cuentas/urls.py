from django.urls import path

from . import views

app_name = 'cuentas'
urlpatterns = [
    path('entrar/', views.Entrar.as_view(), name='entrar'),
    path('salir/', views.Salir.as_view(), name='salir'),
]
