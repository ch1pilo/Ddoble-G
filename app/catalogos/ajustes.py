"""Registro de los catálogos que se editan desde Ajustes (nada de datos fijos en el código)."""
from . import forms
from .models import Categoria, EscalaDescuento, EstadoPedido, FormaPago, Pais, PrefijoTelefono, Zona


class Catalogo:
    def __init__(self, slug, modelo, titulo, singular, formulario, columnas, ayuda=''):
        self.slug, self.modelo, self.titulo, self.singular = slug, modelo, titulo, singular
        self.formulario, self.columnas, self.ayuda = formulario, columnas, ayuda

    def fila(self, obj):
        celdas = []
        for nombre, _ in self.columnas:
            campo = obj._meta.get_field(nombre)
            valor = getattr(obj, nombre)
            if campo.choices:
                valor = getattr(obj, f'get_{nombre}_display')()
            elif isinstance(valor, bool):
                valor = 'Sí' if valor else 'No'
            celdas.append(valor)
        return celdas[0], [(etq, v) for (_, etq), v in zip(self.columnas[1:], celdas[1:])]


CATALOGOS = {c.slug: c for c in [
    Catalogo('tiendas', Categoria, 'Tiendas', 'tienda',
             forms.TiendaForm,
             [('nombre', 'Nombre'), ('prefijo', 'Prefijo'), ('ultimo_numero', 'Último n.º'), ('cuenta_compras', 'Cuenta compras para descuento')],
             'De dónde vienen los pedidos. El prefijo numera las facturas de cada tienda; el «último n.º» lo mueve el sistema.'),
    Catalogo('estados', EstadoPedido, 'Estados del pedido', 'estado',
             forms.fabricar(EstadoPedido, ['nombre', 'orden', 'es_final']),
             [('orden', 'Orden'), ('nombre', 'Nombre'), ('es_final', 'Es final')]),
    Catalogo('escalas', EscalaDescuento, 'Escala de descuento', 'escala', forms.EscalaForm,
             [('categoria', 'Categoría'), ('desde_compra', 'Desde la compra'), ('porcentaje', '%')],
             'El sistema avisará «este cliente ya tiene N compras, le corresponde X %». La define la clienta.'),
    Catalogo('zonas', Zona, 'Zonas', 'zona', forms.fabricar(Zona, ['nombre', 'modalidad']),
             [('nombre', 'Nombre'), ('modalidad', 'Modalidad')]),
    Catalogo('paises', Pais, 'Países', 'país', forms.fabricar(Pais, ['nombre', 'codigo']),
             [('nombre', 'Nombre'), ('codigo', 'Código')]),
    Catalogo('prefijos', PrefijoTelefono, 'Prefijos telefónicos', 'prefijo', forms.PrefijoForm,
             [('pais', 'País'), ('codigo', 'Prefijo'), ('tipo', 'Tipo')]),
    Catalogo('formas-pago', FormaPago, 'Formas de pago', 'forma de pago', forms.fabricar(FormaPago, ['nombre', 'moneda', 'pide_referencia']),
             [('nombre', 'Nombre'), ('moneda', 'Moneda'), ('pide_referencia', 'Pide referencia')],
             'Las que aparecen al registrar un abono. La referencia se exige solo si se marca.'),
]}

# Menú de Ajustes (como en la maqueta): (texto, ícono, nombre de la URL, argumento o None, permiso que lo habilita)
AJUSTES = 'catalogos.gestionar_ajustes'
MENU = [
    ('Datos de la tienda', 'receipt', 'ajustes:comprobante', None, AJUSTES),
    ('Tiendas', 'tag', 'ajustes:lista', 'tiendas', AJUSTES),
    ('Escala de descuento', 'percent', 'ajustes:lista', 'escalas', AJUSTES),
    ('Estados del pedido', 'list', 'ajustes:lista', 'estados', AJUSTES),
    ('Zonas', 'map-pin', 'ajustes:lista', 'zonas', AJUSTES),
    ('Formas de pago', 'wallet', 'ajustes:lista', 'formas-pago', AJUSTES),
    ('Países y prefijos', 'globe', 'ajustes:lista', 'paises', AJUSTES),
    ('Usuarios', 'users', 'ajustes:usuarios', None, 'auth.view_user'),
    ('Grupos y permisos', 'shield', 'ajustes:grupos', None, 'cuentas.gestionar_grupos'),
]
