from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('tasas', '0001_initial')]
    operations = [
        migrations.AlterModelOptions(
            name='tasacambio',
            options={'ordering': ['-consultada', '-id'], 'verbose_name': 'tasa de cambio', 'verbose_name_plural': 'tasas de cambio',
                     'permissions': [('actualizar_tasa', 'Puede actualizar la tasa BCV'),
                                     ('registrar_tasa_propia', 'Puede registrar una tasa propia'),
                                     ('cambiar_fuente_tasa', 'Puede cambiar la fuente de la tasa')]},
        ),
    ]
