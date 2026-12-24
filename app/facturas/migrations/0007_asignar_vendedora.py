"""Asignación de vendedora responsable en la factura (venta y cobro) + permiso facturas.asignar_factura."""
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

from nucleo.migraciones import dar_permisos_a_administrador


def poblar_asignada_y_permiso(apps, schema_editor):
    Factura = apps.get_model('facturas', 'Factura')
    Factura.objects.filter(asignada_a__isnull=True).update(asignada_a=models.F('creada_por'))
    dar_permisos_a_administrador(apps, ['facturas'])


class Migration(migrations.Migration):

    dependencies = [
        ('facturas', '0006_archivadas_prorroga_permiso_total'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='factura',
            name='asignada_a',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name='facturas_asignadas', to=settings.AUTH_USER_MODEL,
                verbose_name='vendedora asignada',
            ),
        ),
        migrations.AlterModelOptions(
            name='factura',
            options={
                'ordering': ['-creada_en', '-id'],
                'permissions': [
                    ('convertir_factura', 'Puede convertir un borrador en factura'),
                    ('cambiar_estado', 'Puede cambiar el estado del pedido'),
                    ('anular_factura', 'Puede anular facturas'),
                    ('registrar_abono', 'Puede registrar abonos'),
                    ('anular_abono', 'Puede anular abonos'),
                    ('generar_comprobante', 'Puede generar y compartir comprobantes'),
                    ('ver_total_por_cobrar', 'Puede ver el monto total por cobrar'),
                    ('asignar_factura', 'Puede asignar facturas y cobros a vendedoras'),
                ],
            },
        ),
        migrations.AddIndex(
            model_name='factura',
            index=models.Index(fields=['asignada_a'], name='facturas_fa_asignad_40d836_idx'),
        ),
        migrations.RunPython(poblar_asignada_y_permiso, migrations.RunPython.noop),
    ]
