"""Archivado automático de facturas pagadas, contador de 15 días al llegar y permiso ver_total_por_cobrar."""
from django.db import migrations, models
from django.utils import timezone

from nucleo.migraciones import dar_permisos_a_administrador


def poblar_existentes_y_permisos(apps, schema_editor):
    Factura = apps.get_model('facturas', 'Factura')
    HistorialEstado = apps.get_model('facturas', 'HistorialEstado')

    ahora = timezone.now()
    Factura.objects.filter(tipo='factura', anulada=False, estado_pago='pagado').update(archivada=True, archivada_en=ahora)

    candidatas = Factura.objects.filter(
        tipo='factura', anulada=False, estado_pedido__cuenta_dias_guardado=True, estado_pedido__es_final=False
    ).select_related('estado_pedido')
    for f in candidatas:
        entradas = list(HistorialEstado.objects.filter(factura_id=f.pk).select_related('estado_nuevo').order_by('-fecha', '-id'))
        inicio = None
        for h in entradas:
            if h.estado_nuevo.cuenta_dias_guardado and not h.estado_nuevo.es_final:
                inicio = timezone.localtime(h.fecha).date()
            else:
                break
        Factura.objects.filter(pk=f.pk).update(disponible_desde=inicio or timezone.localdate())

    dar_permisos_a_administrador(apps, ['facturas'])


class Migration(migrations.Migration):

    dependencies = [
        ('catalogos', '0008_estado_cuenta_dias_guardado'),
        ('facturas', '0005_numeracion_anual'),
    ]

    operations = [
        migrations.AddField(
            model_name='factura',
            name='archivada',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='factura',
            name='archivada_en',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='factura',
            name='disponible_desde',
            field=models.DateField(blank=True, editable=False, null=True),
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
                ],
            },
        ),
        migrations.AddIndex(
            model_name='factura',
            index=models.Index(fields=['tipo', 'archivada'], name='facturas_fa_tipo_90f094_idx'),
        ),
        migrations.RunPython(poblar_existentes_y_permisos, migrations.RunPython.noop),
    ]
