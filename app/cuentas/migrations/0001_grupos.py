"""Grupos «Administrador» (todo) y «Ayudante» (crear/editar clientes y ver). Superusuario aparte.

Los permisos se crean aquí mismo (Django los crea normalmente después de migrar) para poder asignarlos.
"""
from django.contrib.auth.management import create_permissions
from django.db import migrations

APPS_ADMIN = ['catalogos', 'clientes', 'tasas']
PERMISOS_AYUDANTE = [
    ('clientes', 'view_cliente'), ('clientes', 'add_cliente'), ('clientes', 'change_cliente'),
    ('tasas', 'view_tasacambio'),
]


def crear(apps, schema_editor):
    for etiqueta in ['auth', 'catalogos', 'clientes', 'tasas', 'bitacora']:
        config = apps.get_app_config(etiqueta)
        config.models_module = True
        create_permissions(config, apps=apps, verbosity=0)
        config.models_module = None

    Group = apps.get_model('auth', 'Group')
    Permission = apps.get_model('auth', 'Permission')

    admin, _ = Group.objects.get_or_create(name='Administrador')
    permisos = list(Permission.objects.filter(content_type__app_label__in=APPS_ADMIN).exclude(codename__startswith='delete_'))  # nada se borra
    permisos += list(Permission.objects.filter(content_type__app_label='bitacora', codename='view_bitacora'))
    permisos += list(Permission.objects.filter(content_type__app_label='auth',
                                               codename__in=['add_user', 'change_user', 'view_user', 'view_group']))
    admin.permissions.set(permisos)

    ayudante, _ = Group.objects.get_or_create(name='Ayudante')
    ayudante.permissions.set([
        Permission.objects.get(content_type__app_label=app, codename=cod) for app, cod in PERMISOS_AYUDANTE])


class Migration(migrations.Migration):
    dependencies = [
        ('auth', '0012_alter_user_first_name_max_length'),
        ('bitacora', '0001_initial'),
        ('catalogos', '0002_datos_iniciales'),
        ('clientes', '0001_initial'),
        ('tasas', '0001_initial'),
    ]
    operations = [migrations.RunPython(crear, migrations.RunPython.noop)]
