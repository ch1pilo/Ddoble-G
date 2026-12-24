"""Permiso facturas.archivar_factura para que Georgina decida cuáles facturas aprobadas o pagadas archivar o desarchivar."""
from django.db import migrations

from nucleo.migraciones import dar_permisos_a_administrador


def permiso_archivar(apps, schema_editor):
    dar_permisos_a_administrador(apps, ['facturas'])


class Migration(migrations.Migration):

    dependencies = [
        ('facturas', '0007_asignar_vendedora'),
    ]

    operations = [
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
                    ('archivar_factura', 'Puede archivar y desarchivar facturas'),
                ],
            },
        ),
        migrations.RunPython(permiso_archivar, migrations.RunPython.noop),
    ]
