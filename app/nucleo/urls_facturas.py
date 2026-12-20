from django.urls import path

from . import views

app_name = 'facturas'
urlpatterns = [path('', views.facturas_vacia, name='lista')]
