"""Datos iniciales. Son un punto de partida: todo se edita luego desde Ajustes (nada fijo en el código).

La escala de descuento queda VACÍA a propósito: la define la clienta.
"""
from django.db import migrations


def cargar(apps, schema_editor):
    Pais = apps.get_model('catalogos', 'Pais')
    Prefijo = apps.get_model('catalogos', 'PrefijoTelefono')
    Zona = apps.get_model('catalogos', 'Zona')
    Categoria = apps.get_model('catalogos', 'Categoria')
    Estado = apps.get_model('catalogos', 'EstadoPedido')
    Forma = apps.get_model('catalogos', 'FormaPago')
    Config = apps.get_model('catalogos', 'Configuracion')

    venezuela, _ = Pais.objects.get_or_create(codigo='+58', defaults={'nombre': 'Venezuela'})
    for codigo, tipo in [('412', 'movil'), ('414', 'movil'), ('416', 'movil'), ('422', 'movil'),
                         ('424', 'movil'), ('426', 'movil'), ('261', 'fijo')]:
        Prefijo.objects.get_or_create(pais=venezuela, codigo=codigo, defaults={'tipo': tipo})

    for nombre, modalidad in [('Maracaibo', 'retiro'), ('San Francisco', 'envio'), ('Cabimas', 'envio'),
                              ('Caracas', 'envio'), ('Valencia', 'envio'), ('Otra ciudad', 'envio')]:
        Zona.objects.get_or_create(nombre=nombre, defaults={'modalidad': modalidad})

    for nombre, prefijo, cuenta in [('Shein', 'S', True), ('Temu', 'T', False), ('AliExpress y Amazon', 'A', False)]:
        Categoria.objects.get_or_create(nombre=nombre, defaults={'prefijo': prefijo, 'cuenta_compras': cuenta})

    for orden, (nombre, final) in enumerate([
            ('Pendiente por procesar', False), ('Pedido en vía', False), ('Disponible para retirar', False),
            ('Disponible para enviar', False), ('Entregado / enviado', True)], start=1):
        Estado.objects.get_or_create(nombre=nombre, defaults={'orden': orden, 'es_final': final})

    for nombre in ['Pago móvil', 'Zelle', 'Efectivo $', 'Efectivo Bs', 'Binance']:
        Forma.objects.get_or_create(nombre=nombre)

    for clave, valor in [('fuente_tasa', 'bcv_usd'), ('nombre_tienda', 'Doble G Collection'),
                         ('telefono_tienda', '+584127802731')]:
        Config.objects.get_or_create(clave=clave, defaults={'valor': valor})


class Migration(migrations.Migration):
    dependencies = [('catalogos', '0001_initial')]
    operations = [migrations.RunPython(cargar, migrations.RunPython.noop)]
