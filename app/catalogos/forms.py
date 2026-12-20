import re

from django import forms
from django.forms import modelform_factory

from .models import Categoria, EscalaDescuento, EstadoPedido, FormaPago, Pais, PrefijoTelefono, Zona


def fabricar(modelo, campos):
    """ModelForm de un catálogo (sin 'activo': eso solo cambia con activar/desactivar)."""
    return modelform_factory(modelo, fields=campos)


class EscalaForm(forms.ModelForm):
    class Meta:
        model = EscalaDescuento
        fields = ['categoria', 'desde_compra', 'porcentaje']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['categoria'].queryset = Categoria.objects.filter(activo=True)


class PrefijoForm(forms.ModelForm):
    class Meta:
        model = PrefijoTelefono
        fields = ['pais', 'codigo', 'tipo']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['pais'].queryset = Pais.objects.filter(activo=True)


class ComprobanteForm(forms.Form):
    nombre_tienda = forms.CharField(label='Nombre de la tienda', max_length=120)
    telefono_tienda = forms.CharField(label='Teléfono de la tienda', max_length=20,
                                      help_text='Con código de país, por ejemplo +584127802731.')

    def clean_telefono_tienda(self):
        valor = re.sub(r'[\s\-]', '', self.cleaned_data['telefono_tienda'])
        if not re.fullmatch(r'\+\d{8,15}', valor):
            raise forms.ValidationError('Escriba el teléfono con + y el código de país, por ejemplo +584127802731.')
        return valor


class MotivoForm(forms.Form):
    motivo = forms.CharField(max_length=255, error_messages={'required': 'Debe escribir el motivo para desactivar.'})
