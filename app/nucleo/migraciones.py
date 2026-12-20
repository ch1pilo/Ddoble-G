"""Ayuda para migraciones: crea los permisos de unas apps y se los da al grupo «Administrador» (sin delete_*)."""
from django.contrib.auth.management import create_permissions


def dar_permisos_a_administrador(apps, etiquetas):
    for etiqueta in etiquetas:
        config = apps.get_app_config(etiqueta)
        anterior = getattr(config, 'models_module', None)
        config.models_module = True
        create_permissions(config, apps=apps, verbosity=0)
        config.models_module = anterior
    Group = apps.get_model('auth', 'Group')
    Permission = apps.get_model('auth', 'Permission')
    admin, _ = Group.objects.get_or_create(name='Administrador')
    permisos = Permission.objects.filter(content_type__app_label__in=etiquetas).exclude(codename__startswith='delete_')
    admin.permissions.add(*permisos)
