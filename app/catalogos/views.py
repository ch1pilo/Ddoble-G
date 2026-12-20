from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from bitacora import servicios as bit
from nucleo.permisos import permiso_requerido

from .ajustes import CATALOGOS, MENU
from .forms import ComprobanteForm, MotivoForm
from .models import Configuracion

AJUSTES = 'catalogos.gestionar_ajustes'


def _catalogo(slug):
    try:
        return CATALOGOS[slug]
    except KeyError:
        raise Http404('Catálogo desconocido.')


@permiso_requerido(AJUSTES)
def menu(request):
    puede_usuarios = request.user.has_perm('auth.view_user')
    grupos = []
    for titulo, items in MENU:
        entradas = [(t, i, s) for t, i, s in items if s != 'usuarios' or puede_usuarios]
        if entradas:
            grupos.append((titulo, entradas))
    return render(request, 'ajustes/menu.html', {'seccion': 'ajustes', 'grupos': grupos})


@permiso_requerido(AJUSTES)
def lista(request, slug):
    cat = _catalogo(slug)
    objetos = cat.modelo.objects.all()
    filas = []
    for o in objetos:
        titulo, celdas = cat.fila(o)
        filas.append({'obj': o, 'titulo': titulo, 'celdas': celdas})
    return render(request, 'ajustes/lista.html', {'seccion': 'ajustes', 'cat': cat, 'filas': filas, 'motivo_form': MotivoForm()})


@permiso_requerido(AJUSTES)
def editar(request, slug, pk=None):
    cat = _catalogo(slug)
    obj = get_object_or_404(cat.modelo, pk=pk) if pk else None
    form = cat.formulario(request.POST or None, instance=obj)
    if request.method == 'POST' and form.is_valid():
        bit.guardar_formulario(request.user, form)
        messages.success(request, f'Se guardó: {form.instance}.')
        return redirect('ajustes:lista', slug=slug)
    return render(request, 'ajustes/form.html', {'seccion': 'ajustes', 'cat': cat, 'form': form, 'obj': obj})


@require_POST
@permiso_requerido(AJUSTES)
def desactivar(request, slug, pk):
    cat = _catalogo(slug)
    obj = get_object_or_404(cat.modelo, pk=pk)
    try:
        bit.desactivar(request.user, obj, request.POST.get('motivo'))
        messages.success(request, f'Se desactivó: {obj}.')
    except bit.ReglaNegocioError as error:
        messages.error(request, str(error))
    return redirect('ajustes:lista', slug=slug)


@require_POST
@permiso_requerido(AJUSTES)
def activar(request, slug, pk):
    cat = _catalogo(slug)
    obj = get_object_or_404(cat.modelo, pk=pk)
    bit.activar(request.user, obj)
    messages.success(request, f'Se activó: {obj}.')
    return redirect('ajustes:lista', slug=slug)


@permiso_requerido(AJUSTES)
def comprobante(request):
    inicial = {'nombre_tienda': Configuracion.obtener('nombre_tienda'), 'telefono_tienda': Configuracion.obtener('telefono_tienda')}
    form = ComprobanteForm(request.POST or None, initial=inicial)
    if request.method == 'POST' and form.is_valid():
        for clave, valor in form.cleaned_data.items():
            conf, creada = Configuracion.objects.get_or_create(clave=clave, defaults={'valor': valor})
            if creada:
                bit.registrar(request.user, 'crear', conf, None, bit.instantanea(conf))
            elif conf.valor != valor:
                antes = bit.instantanea(conf)
                conf.valor = valor
                conf.save(update_fields=['valor'])
                bit.registrar(request.user, 'editar', conf, antes, bit.instantanea(conf))
        messages.success(request, 'Datos del comprobante guardados.')
        return redirect('ajustes:comprobante')
    return render(request, 'ajustes/comprobante.html', {'seccion': 'ajustes', 'form': form})
