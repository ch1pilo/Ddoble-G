"""Las librerías que importa el código deben estar en requirements.txt (si no, la imagen de producción no arranca)."""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

# módulo que se importa -> paquete que lo instala
NECESARIOS = {
    'PIL': 'pillow',
    'environ': 'django-environ',
    'MySQLdb': 'mysqlclient',
    'requests': 'requests',
    'gunicorn': 'gunicorn',
}


class RequirementsTest(SimpleTestCase):
    def test_dependencias_usadas_estan_en_requirements(self):
        texto = (Path(settings.BASE_DIR) / 'requirements.txt').read_text(encoding='utf-8').lower()
        paquetes = {linea.split('==')[0].strip() for linea in texto.splitlines() if linea.strip() and not linea.startswith('#')}
        faltan = [paquete for paquete in NECESARIOS.values() if paquete not in paquetes]
        self.assertEqual(faltan, [], f'Faltan en requirements.txt: {faltan}')
