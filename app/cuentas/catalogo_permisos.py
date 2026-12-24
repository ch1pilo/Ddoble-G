"""Permisos que se pueden marcar en un grupo, agrupados por módulo y con etiqueta en español.

Nunca aparecen permisos delete_*: nada se borra. Los códigos son «app.codename» de Django.
"""
MODULOS = [
    ('Clientes', [('clientes.view_cliente', 'Ver'), ('clientes.add_cliente', 'Crear'),
                  ('clientes.change_cliente', 'Editar'), ('clientes.desactivar_cliente', 'Desactivar')]),
    ('Facturas', [('facturas.view_factura', 'Ver'), ('facturas.ver_total_por_cobrar', 'Ver monto total por cobrar'),
                  ('facturas.asignar_factura', 'Asignar a vendedora'),
                  ('facturas.archivar_factura', 'Archivar y desarchivar'),
                  ('facturas.add_factura', 'Crear borrador'),
                  ('facturas.change_factura', 'Editar'), ('facturas.convertir_factura', 'Convertir en factura'),
                  ('facturas.cambiar_estado', 'Cambiar estado'), ('facturas.anular_factura', 'Anular')]),
    ('Abonos', [('facturas.registrar_abono', 'Registrar'), ('facturas.anular_abono', 'Anular')]),
    ('Comprobantes', [('facturas.generar_comprobante', 'Generar y compartir')]),
    ('Tasa', [('tasas.view_tasacambio', 'Ver'), ('tasas.actualizar_tasa', 'Actualizar'),
              ('tasas.registrar_tasa_propia', 'Cargar tasa propia'), ('tasas.cambiar_fuente_tasa', 'Cambiar fuente')]),
    ('Ajustes', [('catalogos.gestionar_ajustes', 'Catálogos (tiendas, estados, zonas, formas de pago…)')]),
    ('Usuarios y grupos', [('auth.view_user', 'Ver usuarios'), ('auth.add_user', 'Crear usuarios'),
                           ('auth.change_user', 'Editar y desactivar usuarios'),
                           ('cuentas.gestionar_grupos', 'Gestionar grupos y permisos')]),
    ('Bitácora', [('bitacora.view_bitacora', 'Ver')]),
]

TODOS = [codigo for _, items in MODULOS for codigo, _ in items]


def permisos_existentes():
    """Permisos del catálogo que existen en la BD, como {'app.codename': Permission}."""
    from django.contrib.auth.models import Permission
    existentes = {f'{p.content_type.app_label}.{p.codename}': p for p in Permission.objects.select_related('content_type')}
    return {c: existentes[c] for c in TODOS if c in existentes}
