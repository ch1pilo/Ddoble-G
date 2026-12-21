"""Elimina Categoria.ultimo_numero: el contador vive ahora en ContadorFactura (por tienda y año)."""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('catalogos', '0006_contador_factura'),
        ('facturas', '0005_numeracion_anual'),
    ]

    operations = [
        migrations.RemoveField(model_name='categoria', name='ultimo_numero'),
    ]
