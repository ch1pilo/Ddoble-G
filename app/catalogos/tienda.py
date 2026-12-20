"""Datos de la tienda que salen en el comprobante. Viven en la tabla Configuracion (nunca fijos en el código)."""
from django.conf import settings

from .models import Configuracion

# clave -> (valor por defecto)
CLAVES = {'nombre_tienda': 'Doble G Collection', 'telefono_tienda': '', 'rif_tienda': '', 'direccion_tienda': '',
          'logo_tienda': '', 'nota_pie': '¡Gracias por tu compra!'}


def datos_tienda():
    """{'nombre', 'telefono', 'rif', 'direccion', 'logo' (ruta relativa a MEDIA o ''), 'logo_url', 'nota'}."""
    valores = {c: Configuracion.obtener(c, d) for c, d in CLAVES.items()}
    logo = valores['logo_tienda']
    return {'nombre': valores['nombre_tienda'], 'telefono': valores['telefono_tienda'], 'rif': valores['rif_tienda'],
            'direccion': valores['direccion_tienda'], 'logo': logo,
            'logo_url': f'{settings.MEDIA_URL}{logo}' if logo else '', 'nota': valores['nota_pie']}
