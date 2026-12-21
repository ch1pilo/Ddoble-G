"""Fecha de corte de la numeración automática (1 de enero de 2027). Vive en Configuracion; Ajustes la edita."""
from django.db import migrations


def sembrar(apps, schema_editor):
    Configuracion = apps.get_model('catalogos', 'Configuracion')
    Configuracion.objects.get_or_create(clave='numeracion_automatica_desde', defaults={'valor': '2027-01-01'})


class Migration(migrations.Migration):

    dependencies = [
        ('catalogos', '0004_zona_retiro_en_tienda'),
    ]

    operations = [
        migrations.RunPython(sembrar, migrations.RunPython.noop),
    ]
