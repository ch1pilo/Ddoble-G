"""Contador de la numeración automática por tienda y año (sustituye a Categoria.ultimo_numero, que se elimina en 0007)."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalogos', '0005_numeracion_automatica_desde'),
    ]

    operations = [
        migrations.CreateModel(
            name='ContadorFactura',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('anio', models.PositiveSmallIntegerField()),
                ('ultimo_numero', models.PositiveIntegerField(default=0)),
                ('categoria', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='contadores', to='catalogos.categoria')),
            ],
            options={
                'verbose_name': 'contador de facturas',
                'verbose_name_plural': 'contadores de facturas',
                'constraints': [models.UniqueConstraint(fields=('categoria', 'anio'), name='contador_unico_por_tienda_y_anio')],
            },
        ),
    ]
