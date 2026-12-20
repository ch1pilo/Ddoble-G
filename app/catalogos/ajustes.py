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
    Catalogo('categorias', Categoria, 'Categorías y numeración', 'categoría',
             forms.fabricar(Categoria, ['nombre', 'prefijo', 'cuenta_compras']),
             [('nombre', 'Nombre'), ('prefijo', 'Prefijo'), ('ultimo_numero', 'Último n.º'), ('cuenta_compras', 'Cuenta compras')],
             'El «último n.º» lo mueve el sistema al facturar; aquí no se edita.'),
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
    Catalogo('formas-pago', FormaPago, 'Formas de pago', 'forma de pago', forms.fabricar(FormaPago, ['nombre']),
             [('nombre', 'Nombre')]),
]}

# Menú de Ajustes por grupos: (título del grupo, [(texto, ícono, url_name, argumento)])
MENU = [
    ('Pedidos', [('Categorías y numeración', 'tag', 'categorias'), ('Estados del pedido', 'list', 'estados'),
                 ('Escala de descuento', 'percent', 'escalas')]),
    ('Clientes', [('Zonas', 'map-pin', 'zonas'), ('Países y prefijos', 'globe', 'paises')]),
    ('Cobros y comprobante', [('Formas de pago', 'wallet', 'formas-pago'), ('Datos del comprobante', 'receipt', 'comprobante')]),
    ('Acceso', [('Usuarios y grupos', 'shield', 'usuarios')]),
]
