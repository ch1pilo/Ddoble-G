import re

from django import forms
from django.db.models import Q
from django.urls import reverse_lazy

from catalogos.models import Pais, PrefijoTelefono, Zona

from .models import MENSAJE_7_DIGITOS, Cliente


class ZonaChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f'{obj.nombre} · {obj.get_modalidad_display()}'


class ClienteForm(forms.ModelForm):
    pais = forms.ModelChoiceField(queryset=Pais.objects.none(), label='País')
    numero = forms.CharField(label='Número (7 dígitos)', strip=True, widget=forms.TextInput(
        attrs={'inputmode': 'numeric', 'autocomplete': 'off', 'placeholder': '6123456'}))
    zona = ZonaChoiceField(queryset=Zona.objects.none())

    field_order = ['nombre', 'apellido', 'pais', 'prefijo_telefono', 'numero', 'zona']

    class Meta:
        model = Cliente
        fields = ['nombre', 'apellido', 'prefijo_telefono', 'numero', 'zona']
        labels = {'prefijo_telefono': 'Prefijo'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        actual = self.instance if self.instance.pk else None
        paises = Pais.objects.filter(activo=True)
        zonas = Zona.objects.filter(activo=True)
        if actual:
            paises = Pais.objects.filter(Q(activo=True) | Q(pk=actual.prefijo_telefono.pais_id))
            zonas = Zona.objects.filter(Q(activo=True) | Q(pk=actual.zona_id))
            self.initial.setdefault('pais', actual.prefijo_telefono.pais_id)
        self.fields['pais'].queryset = paises
        self.fields['zona'].queryset = zonas
        pais_id = self.data.get('pais') if self.is_bound else self.initial.get('pais')
        if not pais_id:
            por_defecto = paises.filter(codigo='+58').first() or paises.first()
            pais_id = por_defecto.pk if por_defecto else None
            self.initial['pais'] = pais_id
        prefijos = PrefijoTelefono.objects.filter(pais_id=pais_id or 0).filter(activo=True)
        if actual:
            prefijos = PrefijoTelefono.objects.filter(pais_id=pais_id or 0).filter(Q(activo=True) | Q(pk=actual.prefijo_telefono_id))
        self.fields['prefijo_telefono'].queryset = prefijos
        self.fields['prefijo_telefono'].empty_label = 'Elija el prefijo'
        self.fields['zona'].empty_label = 'Elija la zona'
        # Selector dependiente: al cambiar el país se cargan sus prefijos (HTMX)
        self.fields['pais'].widget.attrs.update({
            'hx-get': reverse_lazy('clientes:prefijos'), 'hx-trigger': 'change',
            'hx-target': '#id_prefijo_telefono', 'hx-swap': 'innerHTML'})

    def clean_numero(self):
        numero = re.sub(r'[\s\-]', '', self.cleaned_data['numero'])
        if not re.fullmatch(r'\d{7}', numero):
            raise forms.ValidationError(MENSAJE_7_DIGITOS)
        return numero

    def clean(self):
        datos = super().clean()
        pais, prefijo = datos.get('pais'), datos.get('prefijo_telefono')
        if pais and prefijo and prefijo.pais_id != pais.pk:
            self.add_error('prefijo_telefono', 'Ese prefijo no es de ese país.')
        return datos


class FiltroClientesForm(forms.Form):
    q = forms.CharField(required=False)
    zona = forms.ModelChoiceField(queryset=Zona.objects.all(), required=False)
    estado = forms.ChoiceField(required=False, choices=[('activos', 'Activos'), ('inactivos', 'Inactivos'), ('todos', 'Todos')])
