import re

from django import forms
from django.forms import modelform_factory

from .models import Categoria, EscalaDescuento, EstadoPedido, FormaPago, Pais, PrefijoTelefono, Zona


def fabricar(modelo, campos):
    """ModelForm de un catálogo (sin 'activo': eso solo cambia con activar/desactivar)."""
    return modelform_factory(modelo, fields=campos)


class TiendaForm(forms.ModelForm):
    class Meta:
        model = Categoria
        fields = ['nombre', 'prefijo', 'cuenta_compras']
        labels = {'prefijo': 'Prefijo (1 a 3 letras)', 'cuenta_compras': 'Cuenta compras para el aviso de descuento'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['prefijo'].help_text = 'No se puede repetir. Las facturas se numerarán con él: S01, S02…'
        if self.instance.pk and self.instance.tiene_facturas_emitidas():
            self.fields['prefijo'].disabled = True
            self.fields['prefijo'].help_text = 'No se cambia porque ya tiene facturas emitidas.'

    def clean_prefijo(self):
        return (self.cleaned_data['prefijo'] or '').strip().upper()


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
    """Datos de la tienda que salen en el comprobante (se guardan en Configuracion; el logo, en disco como WebP)."""
    nombre_tienda = forms.CharField(label='Nombre de la tienda', max_length=120)
    telefono_tienda = forms.CharField(label='Teléfono', max_length=20, help_text='Con código de país, por ejemplo +584127802731.')
    rif_tienda = forms.CharField(label='RIF (opcional)', max_length=20, required=False, widget=forms.TextInput(attrs={'placeholder': 'J-00000000-0'}))
    direccion_tienda = forms.CharField(label='Dirección corta', max_length=120, required=False, widget=forms.TextInput(attrs={'placeholder': 'Ciudad y zona'}))
    logo = forms.ImageField(label='Logo', required=False, help_text='Se guarda como WebP. Si no sube uno, se usa el logo de la marca.')
    nota_pie = forms.CharField(label='Nota al pie del comprobante', max_length=200, required=False,
                               widget=forms.Textarea(attrs={'rows': 2, 'placeholder': 'Ej.: Gracias por tu compra'}))

    texto_saldo = forms.CharField(label='Frase del monto restante', max_length=120, required=False,
                                  help_text='Sale en el comprobante y en el mensaje de WhatsApp cuando la factura tiene saldo, seguida del monto.',
                                  widget=forms.TextInput(attrs={'placeholder': 'Monto restante para cuando llegue tu pedido'}))

    numeracion_automatica_desde = forms.DateField(
        label='La numeración automática empieza el', required=False,
        widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        help_text='Las facturas con fecha anterior se registran con el número que escribe Georgina; desde esta fecha el sistema numera solo (S01, S02…).')

    archivar_pagadas_automatico = forms.BooleanField(
        label='Archivar automáticamente al quedar pagadas', required=False,
        help_text='Si lo desactivas, las facturas pagadas siguen en la lista hasta que las archives manualmente desde la factura.')

    LOGO_MAXIMO = 2 * 1024 * 1024

    def clean_telefono_tienda(self):
        valor = re.sub(r'[\s\-]', '', self.cleaned_data['telefono_tienda'])
        if not re.fullmatch(r'\+\d{8,15}', valor):
            raise forms.ValidationError('Escriba el teléfono con + y el código de país, por ejemplo +584127802731.')
        return valor

    def clean_logo(self):
        logo = self.cleaned_data.get('logo')
        if logo and logo.size > self.LOGO_MAXIMO:
            raise forms.ValidationError('El logo pesa demasiado (máximo 2 MB).')
        return logo


class MotivoForm(forms.Form):
    motivo = forms.CharField(max_length=255, error_messages={'required': 'Debe escribir el motivo para desactivar.'})
