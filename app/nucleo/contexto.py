from catalogos.models import Configuracion


def tienda(request):
    return {'nombre_tienda': Configuracion.obtener('nombre_tienda', 'Doble G Collection')}
