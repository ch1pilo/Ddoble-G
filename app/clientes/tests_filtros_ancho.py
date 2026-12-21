"""El panel de filtros de Clientes mide lo mismo que el buscador y la lista."""
from pathlib import Path

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from nucleo.pruebas import usuario


class FiltrosAnchoTests(TestCase):
    def test_los_filtros_de_clientes_van_en_fila(self):
        self.client.force_login(usuario('georgina', 'Administrador'))
        html = self.client.get(reverse('clientes:lista')).content.decode()
        panel = html.split('id="filtros"', 1)[1].split('id="filas"', 1)[0]
        self.assertIn('class="fila-filtros', panel)

    def test_el_panel_de_filtros_no_se_sale_del_ancho_de_la_pagina(self):
        css = (Path(settings.BASE_DIR) / 'static/css/app.css').read_text(encoding='utf-8')
        self.assertNotIn('#filtros { max-width: none; }', css)
