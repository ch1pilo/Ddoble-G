from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.models import Group, User
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from bitacora import servicios as bit
from bitacora.models import Bitacora
from nucleo.permisos import permiso_requerido

from .forms import EntrarForm, UsuarioForm


class Entrar(auth_views.LoginView):
    template_name = 'entrar.html'
    authentication_form = EntrarForm
    redirect_authenticated_user = True


class Salir(auth_views.LogoutView):
    pass


def _gestionables():
    """Los superusuarios no se tocan desde la pantalla."""
    return User.objects.filter(is_superuser=False).prefetch_related('groups').order_by('username')


def _foto(usuario):
    datos = bit.instantanea(usuario)
    datos['grupos'] = sorted(usuario.groups.values_list('name', flat=True))
    return datos


@permiso_requerido('auth.view_user')
def usuarios(request):
    return render(request, 'ajustes/usuarios.html', {
        'seccion': 'ajustes', 'usuarios': _gestionables(), 'grupos': Group.objects.order_by('name'),
        'puede_editar': request.user.has_perm('auth.change_user')})


@permiso_requerido('auth.add_user')
def usuario_nuevo(request):
    form = UsuarioForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            usuario = form.save()
            bit.registrar(request.user, Bitacora.Accion.CREAR, usuario, None, _foto(usuario))
        messages.success(request, f'Usuario {usuario.username} creado.')
        return redirect('ajustes:usuarios')
    return render(request, 'ajustes/usuario_form.html', {'seccion': 'ajustes', 'form': form, 'obj': None})


@permiso_requerido('auth.change_user')
def usuario_editar(request, pk):
    obj = get_object_or_404(_gestionables(), pk=pk)
    form = UsuarioForm(request.POST or None, instance=obj)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            antes = _foto(obj)
            usuario = form.save()
            bit.registrar(request.user, Bitacora.Accion.EDITAR, usuario, antes, _foto(usuario))
        messages.success(request, f'Usuario {usuario.username} guardado.')
        return redirect('ajustes:usuarios')
    return render(request, 'ajustes/usuario_form.html', {'seccion': 'ajustes', 'form': form, 'obj': obj})


@require_POST
@permiso_requerido('auth.change_user')
def usuario_desactivar(request, pk):
    obj = get_object_or_404(_gestionables(), pk=pk)
    try:
        motivo = bit.exigir_motivo(request.POST.get('motivo'))
        if obj.pk == request.user.pk:
            raise bit.ReglaNegocioError('No puede desactivarse a sí mismo.')
        with transaction.atomic():
            antes = _foto(obj)
            obj.is_active = False
            obj.save(update_fields=['is_active'])
            bit.registrar(request.user, Bitacora.Accion.DESACTIVAR, obj, antes, _foto(obj), motivo)
        messages.success(request, f'Usuario {obj.username} desactivado.')
    except bit.ReglaNegocioError as error:
        messages.error(request, str(error))
    return redirect('ajustes:usuarios')


@require_POST
@permiso_requerido('auth.change_user')
def usuario_activar(request, pk):
    obj = get_object_or_404(_gestionables(), pk=pk)
    with transaction.atomic():
        antes = _foto(obj)
        obj.is_active = True
        obj.save(update_fields=['is_active'])
        bit.registrar(request.user, Bitacora.Accion.ACTIVAR, obj, antes, _foto(obj))
    messages.success(request, f'Usuario {obj.username} activado.')
    return redirect('ajustes:usuarios')
