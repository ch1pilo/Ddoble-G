"""Lectura de la bitácora para la pantalla: módulo de cada tabla, frase en español y cambios «antes → después».

Solo lee: nada de aquí escribe en la bitácora.
"""
import datetime
from decimal import Decimal, InvalidOperation

from django.urls import reverse
from django.utils import timezone

from .models import Bitacora

# módulo -> tablas (db_table) que le pertenecen
MODULOS = {
    'Facturas': ['facturas_factura'],
    'Abonos': ['facturas_abono'],
    'Clientes': ['clientes_cliente'],
    'Tiendas': ['catalogos_categoria', 'catalogos_escaladescuento'],
    'Zonas': ['catalogos_zona'],
    'Usuarios': ['auth_user', 'auth_group'],
    'Tasa': ['tasas_tasacambio'],
    'Ajustes': ['catalogos_estadopedido', 'catalogos_formapago', 'catalogos_pais', 'catalogos_prefijotelefono', 'catalogos_configuracion'],
}

# tabla -> (artículo + nombre del objeto, campo(s) que lo nombran en la foto, slug de Ajustes para enlazar)
OBJETOS = {
    'facturas_factura': ('la factura', None, None),
    'facturas_abono': ('un abono', None, None),
    'clientes_cliente': ('el cliente', ('nombre', 'apellido'), None),
    'catalogos_categoria': ('la tienda', ('nombre',), 'tiendas'),
    'catalogos_escaladescuento': ('la escala de descuento', None, 'escalas'),
    'catalogos_zona': ('la zona', ('nombre',), 'zonas'),
    'catalogos_pais': ('el país', ('nombre',), 'paises'),
    'catalogos_prefijotelefono': ('el prefijo', ('codigo',), 'prefijos'),
    'catalogos_formapago': ('la forma de pago', ('nombre',), 'formas-pago'),
    'catalogos_estadopedido': ('el estado del pedido', ('nombre',), None),
    'catalogos_configuracion': ('un dato de la tienda', ('clave',), None),
    'tasas_tasacambio': ('la tasa', None, None),
    'auth_user': ('el usuario', ('first_name', 'last_name'), None),
    'auth_group': ('el grupo', ('nombre',), None),
}

VERBOS = {'crear': 'Creó', 'editar': 'Cambió', 'desactivar': 'Desactivó', 'activar': 'Reactivó', 'emitir': 'Convirtió en factura',
          'anular': 'Anuló', 'estado': 'Cambió el estado de'}

# etiquetas de los campos que más cambian; el resto se muestra con su nombre «limpio»
ETIQUETAS = {'nombre': 'Nombre', 'apellido': 'Apellido', 'numero': 'Número', 'prefijo_telefono_id': 'Prefijo', 'zona_id': 'Zona',
             'estado_pedido_id': 'Estado del pedido', 'first_name': 'Nombre', 'last_name': 'Apellido', 'is_active': 'Activo',
             'activo': 'Activo', 'prefijo': 'Prefijo', 'cuenta_compras': 'Cuenta compras', 'moneda': 'Moneda', 'pide_referencia': 'Pide referencia',
             'modalidad': 'Modalidad', 'codigo': 'Código', 'valor': 'Valor', 'total': 'Total', 'descuento_valor': 'Descuento',
             'envio': 'Envío', 'subtotal': 'Subtotal', 'porcentaje': 'Porcentaje', 'desde_compra': 'Desde la compra', 'tipo': 'Tipo',
             'orden': 'Orden', 'es_final': 'Es final', 'grupos': 'Grupos', 'permisos': 'Permisos', 'username': 'Usuario',
             'descuento_tipo': 'Tipo de descuento', 'motivo_desactivacion': 'Motivo de la desactivación',
             'asignada_a_id': 'Vendedora asignada', 'cuenta_dias_guardado': 'Cuenta días guardado', 'archivada': 'Archivada'}
# campos que son consecuencia de otros o puro ruido: no se muestran como «cambio»
IGNORADOS = {'id', 'actualizada_en', 'creada_en', 'creado_en', 'emitida_en', 'anulada_en', 'archivada_en',
             'disponible_desde', 'last_login', 'date_joined', 'password',
             'pagado', 'saldo', 'estado_pago', 'descuento_monto', 'total_bs', 'items', 'tasa_valor', 'tasa_id', 'creada_por_id',
             'registrado_por_id', 'consultada', 'is_staff', 'is_superuser', 'numero_compra', 'ultimo_numero', 'motivo_anulacion',
             'anulada', 'anulado'}
MAX_CAMBIOS = 6


def dias_texto(dia, hoy):
    mes = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'][dia.month - 1]
    base = f'{dia.day} de {mes}'
    if dia.year != hoy.year:
        base += f' de {dia.year}'
    if dia == hoy:
        return f'Hoy, {base}'
    if dia == hoy - datetime.timedelta(days=1):
        return f'Ayer, {base}'
    return base


def modulo_de(tabla):
    for nombre, tablas in MODULOS.items():
        if tabla in tablas:
            return nombre
    return 'Otros'


class Resolutor:
    """Convierte ids guardados en la foto (estado, zona, prefijo…) en nombres, con una consulta por tabla."""

    def __init__(self, entradas):
        from django.contrib.auth import get_user_model
        from catalogos.models import FormaPago, EstadoPedido, Pais, PrefijoTelefono, Zona, Categoria
        from facturas.models import Factura
        User = get_user_model()
        self._mapas = {
            'estado_pedido_id': {o.pk: o.nombre for o in EstadoPedido.objects.all()},
            'zona_id': {o.pk: o.nombre for o in Zona.objects.all()},
            'prefijo_telefono_id': {o.pk: f'{o.pais.codigo} {o.codigo}' for o in PrefijoTelefono.objects.select_related('pais')},
            'forma_pago_id': {o.pk: o.nombre for o in FormaPago.objects.all()},
            'pais_id': {o.pk: o.nombre for o in Pais.objects.all()},
            'categoria_id': {o.pk: o.nombre for o in Categoria.objects.all()},
            'asignada_a_id': {u.pk: (u.get_full_name() or u.username) for u in User.objects.all()},
        }
        ids = set()
        for e in entradas:
            if e.tabla == 'facturas_abono':
                for foto in (e.antes, e.despues):
                    if foto and foto.get('factura_id'):
                        ids.add(foto['factura_id'])
        self.facturas = {f.pk: f for f in Factura.objects.filter(pk__in=ids)}

    def valor(self, campo, v):
        if v is None or v == '':
            return '—'
        if isinstance(v, bool):
            return 'Sí' if v else 'No'
        if campo in self._mapas and isinstance(v, int):
            return self._mapas[campo].get(v, f'#{v}')
        if campo in ('moneda',) and v in ('USD', 'VES'):
            return {'USD': 'Dólares', 'VES': 'Bolívares'}[v]
        if isinstance(v, list):
            return ', '.join(str(x) for x in v) or '—'
        if campo in ('total', 'subtotal', 'envio', 'monto_usd') and isinstance(v, str):
            return _dinero(v)
        return str(v)


def _dinero(texto):
    try:
        d = Decimal(texto).quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError):
        return texto
    return f'{d:,.2f}'.replace(',', '\0').replace('.', ',').replace('\0', '.') + ' $'


def _nombre(tabla, foto):
    if not foto:
        return ''
    if tabla == 'facturas_factura':
        return foto.get('codigo') or f'Borrador {foto.get("id", "")}'.strip()
    if tabla == 'catalogos_escaladescuento':
        return f'desde la compra {foto.get("desde_compra", "")}'
    if tabla == 'tasas_tasacambio':
        return f'{foto.get("valor", "")}'
    campos = OBJETOS.get(tabla, (None, None, None))[1] or ()
    return ' '.join(str(foto.get(c, '')) for c in campos).strip() or (foto.get('username') or '')


def _enlace(e, nombre_foto, resolutor):
    """URL a la que lleva el nombre del objeto (o '')."""
    if e.tabla == 'facturas_factura':
        return reverse('facturas:detalle', args=[e.registro_id])
    if e.tabla == 'clientes_cliente':
        return reverse('clientes:ficha', args=[e.registro_id])
    slug = OBJETOS.get(e.tabla, (None, None, None))[2]
    return reverse('ajustes:lista', args=[slug]) if slug else ''


def _cambios(e, resolutor):
    antes, despues = e.antes or {}, e.despues or {}
    if e.accion in ('crear', 'emitir') and e.tabla != 'facturas_abono':
        return []
    if e.tabla == 'facturas_abono':
        if e.accion == 'crear' and despues:
            monto = _dinero(despues.get('monto_usd', ''))
            forma = resolutor.valor('forma_pago_id', despues.get('forma_pago_id'))
            return [('Abono', '—', f'{monto} · {forma}')]
        return []
    cambios = []
    for clave in list(despues.keys()):
        if clave in IGNORADOS or antes.get(clave) == despues.get(clave) or clave not in antes:
            continue
        etiqueta = ETIQUETAS.get(clave, clave.replace('_id', '').replace('_', ' ').capitalize())
        cambios.append((etiqueta, resolutor.valor(clave, antes.get(clave)), resolutor.valor(clave, despues.get(clave))))
    if e.tabla == 'facturas_factura' and antes.get('items') != despues.get('items') and 'items' in antes:
        cambios.append(('Artículos', 'anteriores', 'actualizados'))
    if e.accion in ('desactivar', 'activar'):
        cambios = [c for c in cambios if c[0] not in ('Activo', 'Motivo de la desactivación')]
    return cambios[:MAX_CAMBIOS]


def describir(entradas):
    """Lista de dicts listos para pintar, en el mismo orden recibido."""
    entradas = list(entradas)
    res = Resolutor(entradas)
    filas = []
    for e in entradas:
        articulo = OBJETOS.get(e.tabla, ('un registro', None, None))[0]
        foto = e.despues or e.antes or {}
        nombre = _nombre(e.tabla, foto)
        verbo = VERBOS.get(e.accion, e.accion.capitalize())
        enlace = _enlace(e, foto, res)
        if e.tabla == 'facturas_abono':
            fid = foto.get('factura_id')
            factura = res.facturas.get(fid)
            nombre = factura.codigo or f'Borrador {factura.pk}' if factura else f'#{fid}'
            enlace = reverse('facturas:detalle', args=[fid]) if factura else ''
            frase = {'crear': 'Registró un abono en', 'anular': 'Anuló un abono en'}.get(e.accion, f'{verbo} un abono en')
        elif e.accion == 'emitir':
            frase = f'{verbo} el borrador de'
            nombre = foto.get('codigo') or nombre
        else:
            frase = f'{verbo} {articulo}'
            if e.tabla == 'auth_user' and e.despues and e.despues.get('username') and not nombre:
                nombre = e.despues['username']
        filas.append({
            'entrada': e, 'frase': frase, 'nombre': nombre, 'enlace': enlace, 'cambios': _cambios(e, res), 'motivo': e.motivo,
            'usuario': (e.usuario.get_full_name() or e.usuario.username) if e.usuario else 'Sistema',
            'hora': timezone.localtime(e.fecha), 'modulo': modulo_de(e.tabla)})
    return filas


def agrupar_por_dia(filas):
    hoy = timezone.localdate()
    grupos = []
    for f in filas:
        dia = f['hora'].date()
        if not grupos or grupos[-1]['dia'] != dia:
            grupos.append({'dia': dia, 'titulo': dias_texto(dia, hoy), 'filas': []})
        grupos[-1]['filas'].append(f)
    return grupos
