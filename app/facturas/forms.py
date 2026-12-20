"""Lee el formulario de factura (texto en pantalla -> datos tipados). Nunca incluye número ni código: no se editan."""
from decimal import Decimal, InvalidOperation
from itertools import zip_longest

from bitacora.servicios import ReglaNegocioError
from catalogos.models import Categoria
from clientes.models import Cliente

from . import servicios
from .models import Factura


def decimal_es(texto):
    """«38,50», «1.234,50» o «38.5» -> Decimal. Vacío -> None."""
    t = (texto or '').strip().replace(' ', '').replace('$', '')
    if not t:
        return None
    if ',' in t:
        t = t.replace('.', '').replace(',', '.')
    try:
        d = Decimal(t)
    except InvalidOperation:
        raise ReglaNegocioError(f'«{texto}» no es un número válido.')
    if not d.is_finite():
        raise ReglaNegocioError(f'«{texto}» no es un número válido.')
    return d


def _entero(texto):
    texto = (texto or '').strip()
    return int(texto) if texto.isdigit() else None


def leer_post(post):
    """Valores crudos del formulario (para volver a pintarlos tal cual si hay errores)."""
    lineas = [{'descripcion': d, 'cantidad': c, 'precio': p}
              for d, c, p in zip_longest(post.getlist('desc'), post.getlist('cant'), post.getlist('precio'), fillvalue='')]
    tipo = post.get('descuento_tipo')
    return {'cliente': _entero(post.get('cliente')), 'categoria': _entero(post.get('categoria')),
            'lineas': lineas or [{'descripcion': '', 'cantidad': '1', 'precio': ''}],
            'descuento_tipo': tipo if tipo in Factura.DescuentoTipo.values else Factura.DescuentoTipo.PORCENTAJE,
            'descuento_valor': post.get('descuento_valor', ''), 'envio': post.get('envio', '')}


def desde_factura(factura):
    """Valores crudos de una factura existente, para editarla."""
    return {'cliente': factura.cliente_id, 'categoria': factura.categoria_id,
            'lineas': [{'descripcion': i.descripcion, 'cantidad': str(i.cantidad),
                        'precio': str(i.precio_unitario).replace('.', ',')} for i in factura.items.all()]
            or [{'descripcion': '', 'cantidad': '1', 'precio': ''}],
            'descuento_tipo': factura.descuento_tipo, 'descuento_valor': str(factura.descuento_valor).replace('.', ','),
            'envio': str(factura.envio).replace('.', ',')}


def a_datos(raw):
    """Convierte lo crudo en los datos que pide el servicio. Lanza ReglaNegocioError con un mensaje claro."""
    items = []
    for i, l in enumerate(raw['lineas'], start=1):
        if not (l['descripcion'].strip() or l['precio'].strip()) and l['cantidad'].strip() in ('', '1'):
            continue  # línea en blanco: se ignora
        cantidad = _entero(l['cantidad'])
        if cantidad is None:
            raise ReglaNegocioError(f'Artículo {i}: la cantidad debe ser un número entero.')
        precio = decimal_es(l['precio'])
        if precio is None:
            raise ReglaNegocioError(f'Artículo {i}: escriba el precio.')
        items.append({'descripcion': l['descripcion'], 'cantidad': cantidad, 'precio_unitario': precio})
    return {'cliente': Cliente.objects.filter(pk=raw['cliente']).first() if raw['cliente'] else None,
            'categoria': Categoria.objects.filter(pk=raw['categoria']).first() if raw['categoria'] else None,
            'items': items, 'descuento_tipo': raw['descuento_tipo'],
            'descuento_valor': decimal_es(raw['descuento_valor']) or Decimal('0'),
            'envio': decimal_es(raw['envio']) or Decimal('0')}


def vista_previa(raw):
    """Totales para mostrar mientras se escribe: tolera líneas incompletas. Es el mismo cálculo del servidor."""
    subtotales, limpias = [], []
    for l in raw['lineas']:
        try:
            cant, precio = _entero(l['cantidad']), decimal_es(l['precio'])
        except ReglaNegocioError:
            cant = precio = None
        if cant and precio is not None and precio >= 0:
            sub = servicios.cuantizar(precio * cant)
            subtotales.append(sub)
            limpias.append({'subtotal': sub})
        else:
            subtotales.append(None)
    try:
        t = servicios.calcular_totales(limpias, raw['descuento_tipo'], decimal_es(raw['descuento_valor']), decimal_es(raw['envio']))
        t['error'] = ''
    except ReglaNegocioError as e:
        t = servicios.calcular_totales(limpias, raw['descuento_tipo'], Decimal('0'), Decimal('0'))
        t['error'] = str(e)
    t['subtotales'] = subtotales
    return t
