"""Formato venezolano: 1.234,50 $ · Bs 1.234,50 · tasa con 4 decimales. Siempre con Decimal."""
from decimal import ROUND_HALF_UP, Decimal

from django import template

register = template.Library()


def _numero(valor, decimales):
    if valor is None or valor == '':
        return ''
    d = Decimal(str(valor)).quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP)
    texto = f'{d:,.{decimales}f}'
    return texto.replace(',', '\0').replace('.', ',').replace('\0', '.')


@register.filter
def dolar(valor):
    texto = _numero(valor, 2)
    return f'{texto} $' if texto else '—'


@register.filter
def bolivar(valor):
    texto = _numero(valor, 2)
    return f'Bs {texto}' if texto else '—'


@register.filter
def tasa(valor):
    return _numero(valor, 4) or '—'


@register.filter
def numero2(valor):
    return _numero(valor, 2)


@register.filter
def pct(valor):
    texto = _numero(valor, 2)
    if texto.endswith(',00'):
        texto = texto[:-3]
    return texto


@register.filter
def mover(valor):
    """Número para un input con coma decimal: 38.5 -> «38,50»."""
    return _numero(valor, 2)
