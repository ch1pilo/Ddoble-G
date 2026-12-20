"""`python manage.py actualizar_tasa`: consulta ve.dolarapi.com (dólar y euro oficiales) y guarda la tasa.

Se ejecuta al arrancar (despliegue/entrypoint.sh) y cada 2 h (despliegue/tareas.sh), igual que Gela.
Si falla la red, queda en el log y el comando termina sin error.
"""
from django.core.management.base import BaseCommand

from tasas.servicios import actualizar_tasas_desde_api

MENSAJES = {'guardada': 'tasa nueva guardada', 'sin_cambios': 'sin cambios', 'error': 'no se pudo consultar (ver log)'}


class Command(BaseCommand):
    help = 'Actualiza la tasa BCV (dólar y euro) desde ve.dolarapi.com.'

    def handle(self, *args, **options):
        for fuente, estado in actualizar_tasas_desde_api().items():
            self.stdout.write(f'{fuente}: {MENSAJES[estado]}')
