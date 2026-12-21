"""Cómo se guardan los archivos estáticos (CSS, JS, imágenes de la marca)."""


def almacen_estaticos(debug):
    """En producción cada archivo lleva una huella en el nombre (marca.3f2a.css).

    El servidor le dice al navegador que guarde los estáticos 30 días; con la huella,
    cada cambio de CSS es un archivo nuevo y el navegador lo baja de una vez.
    """
    if debug:
        return 'django.contrib.staticfiles.storage.StaticFilesStorage'
    return 'django.contrib.staticfiles.storage.ManifestStaticFilesStorage'
