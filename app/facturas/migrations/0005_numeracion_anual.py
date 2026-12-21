"""Numeración automática anual: la factura guarda su año y el número es único por (tienda, año).

Datos: llena `anio` de las automáticas existentes (año de su fecha de factura) y crea los contadores por tienda y año con el
máximo número usado. Las manuales quedan sin año y no cuentan.
"""
from django.db import migrations, models
from django.db.models import Max


def llenar_anio_y_contadores(apps, schema_editor):
    Factura = apps.get_model('facturas', 'Factura')
    ContadorFactura = apps.get_model('catalogos', 'ContadorFactura')
    automaticas = Factura.objects.filter(tipo='factura', numeracion='automatica', numero__isnull=False)
    for f in automaticas.filter(anio__isnull=True).only('id', 'fecha_factura', 'emitida_en'):
        fecha = f.fecha_factura
        if fecha is None:
            from django.utils import timezone
            fecha = timezone.localtime(f.emitida_en).date()
        Factura.objects.filter(pk=f.pk).update(anio=fecha.year)
    for fila in automaticas.exclude(anio__isnull=True).values('categoria_id', 'anio').annotate(maximo=Max('numero')):
        contador, _ = ContadorFactura.objects.get_or_create(categoria_id=fila['categoria_id'], anio=fila['anio'])
        contador.ultimo_numero = max(contador.ultimo_numero, fila['maximo'])
        contador.save()


class Migration(migrations.Migration):

    dependencies = [
        ('catalogos', '0006_contador_factura'),
        ('facturas', '0004_numeracion_manual'),
    ]

    operations = [
        migrations.AddField(
            model_name='factura',
            name='anio',
            field=models.PositiveSmallIntegerField(blank=True, editable=False, null=True),
        ),
        migrations.RunPython(llenar_anio_y_contadores, migrations.RunPython.noop),
        migrations.RemoveConstraint(model_name='factura', name='factura_numero_unico_por_tienda'),
        migrations.AddConstraint(
            model_name='factura',
            constraint=models.UniqueConstraint(fields=('categoria', 'anio', 'numero'), name='factura_numero_unico_por_tienda_y_anio'),
        ),
    ]
