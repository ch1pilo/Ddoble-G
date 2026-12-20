from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.models import Group, User
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from bitacora import servicios as bit
from bitacora.models import Bitacora
from nucleo.permisos import permiso_requerido

from . import grupos as srv_grupos
from .catalogo_permisos import MODULOS
from .forms import EntrarForm, UsuarioForm
from .models import EstadoGrupo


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
    lista = list(_gestionables())
    # motivo de la última desactivación de cada usuario inactivo (sale de la bitácora)
    motivos = {}
    for b in Bitacora.objects.filter(tabla='auth_user', accion=Bitacora.Accion.DESACTIVAR,
                                     registro_id__in=[u.pk for u in lista if not u.is_active]).order_by('fecha', 'id'):
        motivos[b.registro_id] = b.motivo
    for u in lista:
        u.motivo = motivos.get(u.pk, '')
    return render(request, 'ajustes/usuarios.html', {
        'seccion': 'ajustes', 'usuarios': lista,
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
            raise bit.ReglaNegocioError('No puedes desactivarte a ti misma.')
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


# --- Grupos y permisos ---
GRUPOS = 'cuentas.gestionar_grupos'


def _filas_grupos():
    inactivos = dict(EstadoGrupo.objects.filter(activo=False).values_list('grupo_id', 'motivo_desactivacion'))
    return [{'grupo': g, 'activo': g.pk not in inactivos, 'motivo': inactivos.get(g.pk), 'usuarios': g.user_set.count()}
            for g in Group.objects.order_by('name')]


@permiso_requerido(GRUPOS)
def grupos(request):
    return render(request, 'ajustes/grupos.html', {'seccion': 'ajustes', 'filas': _filas_grupos()})


def _modulos_marcados(marcados):
    from .catalogo_permisos import permisos_existentes
    existentes = permisos_existentes()
    return [(titulo, [(c, etq, c in marcados) for c, etq in items if c in existentes]) for titulo, items in MODULOS]


def _formulario_grupo(request, grupo=None):
    nombre = grupo.name if grupo else ''
    marcados = set(srv_grupos.foto(grupo)['permisos']) if grupo else set()
    error = None
    if request.method == 'POST':
        nombre = request.POST.get('nombre', '')
        marcados = set(request.POST.getlist('permisos'))
        try:
            if grupo:
                srv_grupos.editar_grupo(request.user, grupo, nombre, marcados)
                messages.success(request, f'Grupo «{nombre.strip()}» guardado.')
            else:
                srv_grupos.crear_grupo(request.user, nombre, marcados)
                messages.success(request, f'Grupo «{nombre.strip()}» creado.')
            return redirect('ajustes:grupos')
        except bit.ReglaNegocioError as e:
            error = str(e)
    contexto = {'seccion': 'ajustes', 'grupo': grupo, 'nombre': nombre, 'error': error, 'modulos': _modulos_marcados(marcados),
                'activo': srv_grupos.esta_activo(grupo) if grupo else True,
                'motivo': getattr(getattr(grupo, 'estado', None), 'motivo_desactivacion', '') if grupo and EstadoGrupo.objects.filter(grupo=grupo).exists() else ''}
    return render(request, 'ajustes/grupo.html', contexto)


@permiso_requerido(GRUPOS)
def grupo_nuevo(request):
    return _formulario_grupo(request)


@permiso_requerido(GRUPOS)
def grupo_editar(request, pk):
    return _formulario_grupo(request, get_object_or_404(Group, pk=pk))


@require_POST
@permiso_requerido(GRUPOS)
def grupo_desactivar(request, pk):
    grupo = get_object_or_404(Group, pk=pk)
    try:
        srv_grupos.desactivar_grupo(request.user, grupo, request.POST.get('motivo'))
        messages.success(request, f'Grupo «{grupo.name}» desactivado.')
    except bit.ReglaNegocioError as e:
        messages.error(request, str(e))
    return redirect('ajustes:grupo_editar', pk=pk)


@require_POST
@permiso_requerido(GRUPOS)
def grupo_activar(request, pk):
    grupo = get_object_or_404(Group, pk=pk)
    srv_grupos.activar_grupo(request.user, grupo)
    messages.success(request, f'Grupo «{grupo.name}» activado.')
    return redirect('ajustes:grupo_editar', pk=pk)
