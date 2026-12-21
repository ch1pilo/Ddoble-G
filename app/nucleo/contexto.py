from django.conf import settings

from catalogos.models import Configuracion

PERMISOS_AJUSTES = ('catalogos.gestionar_ajustes', 'cuentas.gestionar_grupos', 'auth.view_user', 'bitacora.view_bitacora')


def tienda(request):
    contexto = {'nombre_tienda': Configuracion.obtener('nombre_tienda', 'Doble G Collection')}
    logo = Configuracion.obtener('logo_tienda', '')  # si Datos de la tienda tiene un logo subido, es el favicon
    contexto['logo_tienda_url'] = f'{settings.MEDIA_URL}{logo}' if logo else ''
    usuario = getattr(request, 'user', None)
    contexto['puede_ajustes'] = bool(usuario and usuario.is_authenticated and any(usuario.has_perm(p) for p in PERMISOS_AJUSTES))
    return contexto
