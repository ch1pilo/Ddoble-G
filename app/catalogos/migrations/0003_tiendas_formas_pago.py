"""Tiendas (antes categorías) con motivo de desactivación; formas de pago con moneda y referencia."""
import django.core.validators
from django.db import migrations, models

# (moneda, pide_referencia) por nombre; se ajustan las existentes y se agregan las que falten
FORMAS = {'Pago móvil': ('ves', True), 'Transferencia': ('ves', True), 'Zelle': ('usd', True),
          'Binance': ('usd', True), 'Efectivo $': ('usd', False), 'Efectivo Bs': ('ves', False)}


def datos(apps, schema_editor):
    Forma = apps.get_model('catalogos', 'FormaPago')
    for nombre, (moneda, ref) in FORMAS.items():
        forma, _ = Forma.objects.get_or_create(nombre=nombre)
        forma.moneda, forma.pide_referencia = moneda, ref
        forma.save()


class Migration(migrations.Migration):
    dependencies = [('catalogos', '0002_datos_iniciales')]
    operations = [
        migrations.AlterModelOptions(name='categoria', options={'ordering': ['nombre'], 'verbose_name': 'tienda', 'verbose_name_plural': 'tiendas'}),
        migrations.AlterField(model_name='categoria', name='prefijo', field=models.CharField(
            max_length=3, unique=True, validators=[django.core.validators.RegexValidator('^[A-Za-z]{1,3}$', 'Use de 1 a 3 letras.')])),
        migrations.AddField(model_name='categoria', name='motivo_desactivacion', field=models.CharField(blank=True, max_length=255)),
        migrations.AddField(model_name='estadopedido', name='motivo_desactivacion', field=models.CharField(blank=True, max_length=255)),
        migrations.AddField(model_name='formapago', name='motivo_desactivacion', field=models.CharField(blank=True, max_length=255)),
        migrations.AddField(model_name='formapago', name='moneda', field=models.CharField(
            choices=[('usd', 'Dólares ($)'), ('ves', 'Bolívares (Bs)'), ('ambas', 'Ambas')], default='ambas', max_length=5)),
        migrations.AddField(model_name='formapago', name='pide_referencia', field=models.BooleanField(default=False, verbose_name='pide número de referencia')),
        migrations.RunPython(datos, migrations.RunPython.noop),
    ]
