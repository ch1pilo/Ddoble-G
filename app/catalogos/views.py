from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from bitacora import servicios as bit
from nucleo.permisos import permiso_requerido

from .ajustes import CATALOGOS, MENU
from .forms import ComprobanteForm, MotivoForm
from .models import Configuracion, Pais
from .tienda import archivar_pagadas_automatico, datos_tienda, fecha_corte_numeracion, guardar_logo

AJUSTES = 'catalogos.gestionar_ajustes'


def _catalogo(slug):
    try:
        return CATALOGOS[slug]
    except KeyError:
        raise Http404('Catálogo desconocido.')


def menu(request):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    entradas = []
    for texto, ico, nombre, arg, permiso in MENU:
        if request.user.is_active and request.user.has_perm(permiso):
            entradas.append((texto, ico, reverse(nombre, args=[arg] if arg else [])))
    if not entradas:
        raise PermissionDenied('No tiene permiso para esta pantalla.')
    return render(request, 'ajustes/menu.html', {'seccion': 'ajustes', 'entradas': entradas})


@permiso_requerido(AJUSTES)
def lista(request, slug):
    cat = _catalogo(slug)
    if slug == 'paises':
        paises = Pais.objects.prefetch_related('prefijos').all()
        return render(request, 'ajustes/paises.html', {'seccion': 'ajustes', 'cat': cat, 'paises': paises})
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
    inicial = {}
    if obj is None and slug == 'prefijos' and (request.GET.get('pais') or '').isdigit():
        inicial['pais'] = int(request.GET['pais'])  # «+ Agregar prefijo» desde la tarjeta de un país
    form = cat.formulario(request.POST or None, instance=obj, initial=inicial)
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
    t = datos_tienda()
    inicial = {'nombre_tienda': t['nombre'], 'telefono_tienda': t['telefono'], 'rif_tienda': t['rif'],
               'direccion_tienda': t['direccion'], 'nota_pie': t['nota'], 'texto_saldo': t['texto_saldo'],
               'numeracion_automatica_desde': fecha_corte_numeracion(),
               'archivar_pagadas_automatico': archivar_pagadas_automatico()}
    form = ComprobanteForm(request.POST or None, request.FILES or None, initial=inicial)
    if request.method == 'POST' and form.is_valid():
        valores = {c: v for c, v in form.cleaned_data.items() if c != 'logo'}
        corte = valores.pop('numeracion_automatica_desde', None)
        if corte:
            valores['numeracion_automatica_desde'] = corte.isoformat()
        auto_arch = valores.pop('archivar_pagadas_automatico', False)
        valores['archivar_pagadas_automatico'] = '1' if auto_arch else '0'
        if form.cleaned_data.get('logo'):
            valores['logo_tienda'] = guardar_logo(form.cleaned_data['logo'])
        for clave, valor in valores.items():
            conf, creada = Configuracion.objects.get_or_create(clave=clave, defaults={'valor': valor})
            if creada:
                bit.registrar(request.user, 'crear', conf, None, bit.instantanea(conf))
            elif conf.valor != valor:
                antes = bit.instantanea(conf)
                conf.valor = valor
                conf.save(update_fields=['valor'])
                bit.registrar(request.user, 'editar', conf, antes, bit.instantanea(conf))
        messages.success(request, 'Datos de la tienda guardados.')
        return redirect('ajustes:comprobante')
    return render(request, 'ajustes/comprobante.html', {'seccion': 'ajustes', 'form': form, 'tienda': t})
