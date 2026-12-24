"""Datos de la tienda que salen en el comprobante. Viven en la tabla Configuracion (nunca fijos en el código)."""
import base64
import datetime
import hashlib
import io
import mimetypes
from pathlib import Path

from django.conf import settings
from PIL import Image

from .models import Configuracion

# clave -> (valor por defecto)
CLAVES = {'nombre_tienda': 'Doble G Collection', 'telefono_tienda': '', 'rif_tienda': '', 'direccion_tienda': '',
          'logo_tienda': '', 'nota_pie': '¡Gracias por tu compra!',
          'texto_saldo': 'Monto restante para cuando llegue tu pedido'}


def archivar_pagadas_automatico():
    """Si está activo ('1'), las facturas pasan a archivadas solas al quedar pagadas; si es '0', Georgina decide cuáles archivar."""
    return Configuracion.obtener('archivar_pagadas_automatico', '0') == '1'


def logo_data_url(ruta_relativa):
    """Data URL base64 del logo en disco para incrustarlo en el comprobante (evita que WebKit/iPhone capture el PDF en blanco)."""
    if not ruta_relativa:
        return ''
    archivo = (Path(settings.MEDIA_ROOT) / ruta_relativa).resolve()
    raiz = Path(settings.MEDIA_ROOT).resolve()
    if raiz not in archivo.parents or not archivo.is_file():
        return ''
    mime = mimetypes.guess_type(archivo.name)[0] or 'image/webp'
    return f'data:{mime};base64,{base64.b64encode(archivo.read_bytes()).decode("ascii")}'


def datos_tienda():
    """{'nombre', 'telefono', 'rif', 'direccion', 'logo' (ruta relativa a MEDIA o ''), 'logo_url', 'logo_data_url', 'nota'}."""
    valores = {c: Configuracion.obtener(c, d) for c, d in CLAVES.items()}
    logo = valores['logo_tienda']
    logo_url = f'{settings.MEDIA_URL}{logo}' if logo else ''
    return {'nombre': valores['nombre_tienda'], 'telefono': valores['telefono_tienda'], 'rif': valores['rif_tienda'],
            'direccion': valores['direccion_tienda'], 'logo': logo,
            'logo_url': logo_url, 'logo_data_url': logo_data_url(logo) or logo_url, 'nota': valores['nota_pie'],
            'texto_saldo': valores['texto_saldo']}


LOGO_LADO_MAXIMO = 600


def guardar_logo(archivo):
    """Convierte la imagen subida a WebP (máximo 600 px de lado), la guarda en MEDIA_ROOT/tienda/ y devuelve la ruta relativa.

    Nunca se guarda la imagen en la base de datos: solo la ruta. Los logos anteriores se conservan en disco.
    """
    with Image.open(archivo) as img:
        img.load()
        img = img.convert('RGBA' if img.mode in ('RGBA', 'LA', 'P') else 'RGB')
        img.thumbnail((LOGO_LADO_MAXIMO, LOGO_LADO_MAXIMO))
        buffer = io.BytesIO()
        img.save(buffer, 'WEBP', quality=90)
    contenido = buffer.getvalue()
    nombre = f'tienda/logo-{hashlib.sha1(contenido).hexdigest()[:12]}.webp'
    destino = Path(settings.MEDIA_ROOT) / nombre
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(contenido)
    return nombre


CLAVE_CORTE = 'numeracion_automatica_desde'
CORTE_POR_DEFECTO = datetime.date(2027, 1, 1)  # solo si la clave no existe o está dañada; el valor real vive en Configuracion


def fecha_corte_numeracion():
    """Desde esta fecha las facturas se numeran solas; antes, el número se escribe a mano."""
    try:
        return datetime.date.fromisoformat(Configuracion.obtener(CLAVE_CORTE, '').strip())
    except ValueError:
        return CORTE_POR_DEFECTO
