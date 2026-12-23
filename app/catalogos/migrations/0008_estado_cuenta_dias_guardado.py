"""Marca como «cuenta días guardado» los estados de llegada («Disponible…») existentes."""
from django.db import migrations, models


def marcar_disponibles(apps, schema_editor):
    EstadoPedido = apps.get_model('catalogos', 'EstadoPedido')
    EstadoPedido.objects.filter(es_final=False, nombre__icontains='disponible').update(cuenta_dias_guardado=True)


class Migration(migrations.Migration):

    dependencies = [
        ('catalogos', '0007_quitar_ultimo_numero'),
    ]

    operations = [
        migrations.AddField(
            model_name='estadopedido',
            name='cuenta_dias_guardado',
            field=models.BooleanField(default=False, verbose_name='cuenta días guardado (aviso de 15 días)'),
        ),
        migrations.RunPython(marcar_disponibles, migrations.RunPython.noop),
    ]
