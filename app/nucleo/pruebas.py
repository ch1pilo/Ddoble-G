"""Ayudas para las pruebas: grupos de prueba creados con los permisos que cada prueba necesita."""
from django.contrib.auth.models import Group, Permission, User

CLAVE = 'clave-de-prueba-123'


def grupo_con(nombre, *codigos):
    """Crea un grupo con permisos «app.codename»."""
    grupo = Group.objects.create(name=nombre)
    for codigo in codigos:
        app, cod = codigo.split('.')
        grupo.permissions.add(Permission.objects.get(content_type__app_label=app, codename=cod))
    return grupo


def grupo_ayudante():
    """Un grupo de prueba que solo ve y crea/edita clientes y ve la tasa."""
    return grupo_con('Ayudante de prueba', 'clientes.view_cliente', 'clientes.add_cliente',
                     'clientes.change_cliente', 'tasas.view_tasacambio')


def usuario(nombre, grupo=None):
    """Usuario de prueba; `grupo` puede ser un Group o el nombre de uno existente."""
    u = User.objects.create_user(nombre, password=CLAVE)
    if isinstance(grupo, str):
        grupo = Group.objects.get(name=grupo)
    if grupo is not None:
        u.groups.add(grupo)
    return u
