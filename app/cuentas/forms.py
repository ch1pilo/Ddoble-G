from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import Group, User
from django.db.models import Q


class EntrarForm(AuthenticationForm):
    username = forms.CharField(label='Usuario', widget=forms.TextInput(attrs={'autofocus': True, 'autocomplete': 'username'}))
    password = forms.CharField(label='Contraseña', strip=False, widget=forms.PasswordInput(attrs={'autocomplete': 'current-password'}))
    error_messages = {
        'invalid_login': 'Usuario o contraseña incorrectos.',
        'inactive': 'Este usuario está desactivado.',
    }


class UsuarioForm(forms.ModelForm):
    grupo = forms.ModelChoiceField(queryset=Group.objects.none(), label='Grupo', empty_label='Elija el grupo')
    password1 = forms.CharField(label='Contraseña', strip=False, required=False, widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))
    password2 = forms.CharField(label='Repita la contraseña', strip=False, required=False, widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))

    class Meta:
        model = User
        fields = ['username', 'first_name', 'last_name']
        labels = {'username': 'Usuario', 'first_name': 'Nombre', 'last_name': 'Apellido'}
        help_texts = {'username': ''}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        activos = Group.objects.exclude(estado__activo=False)
        if self.instance.pk and self.instance.groups.exists():
            activos = Group.objects.filter(Q(pk__in=self.instance.groups.values('pk')) | Q(pk__in=activos.values('pk')))
        self.fields['grupo'].queryset = activos.order_by('name')
        if self.instance.pk:
            self.fields['username'].disabled = True
            grupo = self.instance.groups.first()
            self.initial['grupo'] = grupo.pk if grupo else None
            self.fields['password1'].label = 'Nueva contraseña (opcional)'
        else:
            self.fields['password1'].required = True
            self.fields['password2'].required = True

    def clean(self):
        datos = super().clean()
        p1, p2 = datos.get('password1'), datos.get('password2')
        if p1 or p2:
            if p1 != p2:
                self.add_error('password2', 'Las contraseñas no coinciden.')
            else:
                try:
                    password_validation.validate_password(p1, self.instance)
                except forms.ValidationError as error:
                    self.add_error('password1', error)
        return datos

    def save(self, commit=True):
        usuario = super().save(commit=False)
        if self.cleaned_data.get('password1'):
            usuario.set_password(self.cleaned_data['password1'])
        if commit:
            usuario.save()
            usuario.groups.set([self.cleaned_data['grupo']])
        return usuario
