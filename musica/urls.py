"""URLs propias de `musica`.

Hasta la pantalla de recorte, esta app no tenia ninguna: sus paginas las sirve
Wagtail por el arbol. El flujo de importacion no son paginas de contenido, son
herramientas de autoria, asi que necesitan ruta propia.
"""

from django.urls import path

from musica import audicion, enlaces, invitados, letras, pistas, recortador, servido, videos

app_name = "musica"

urlpatterns = [
    # Fichas de audición (fase 111): se editan desde la propia página.
    path("libros/<int:libro_id>/fichas/", audicion.crear_ficha, name="crear_ficha"),
    path(
        "fichas/<int:page_id>/audiometrico/",
        audicion.anadir_audiometrico,
        name="anadir_audiometrico",
    ),
    path("fichas/<int:page_id>/dictado/", audicion.anadir_dictado, name="anadir_dictado"),
    path("fichas/<int:page_id>/imagen/", audicion.anadir_dictado_imagen, name="anadir_dictado_imagen"),
    path(
        "fichas/<int:page_id>/ejercicios/<str:bloque_id>/audio/",
        audicion.subir_audio,
        name="subir_audio",
    ),
    path(
        "fichas/<int:page_id>/ejercicios/<str:bloque_id>/quitar-audio/",
        audicion.quitar_audio,
        name="quitar_audio",
    ),
    path(
        "fichas/<int:page_id>/ejercicios/<str:bloque_id>/dictado/",
        audicion.editar_dictado,
        name="editar_dictado",
    ),
    path(
        "fichas/<int:page_id>/ejercicios/<str:bloque_id>/regenerar/",
        audicion.regenerar_ejercicio,
        name="regenerar_ejercicio",
    ),
    path(
        "fichas/<int:page_id>/ejercicios/<str:bloque_id>/borrar/",
        audicion.borrar_ejercicio,
        name="borrar_ejercicio",
    ),
    path(
        "fichas/<int:page_id>/ejercicios/<str:bloque_id>/mover/",
        audicion.mover_ejercicio,
        name="mover_ejercicio",
    ),
    # Patrones de piano (fase 114): otro tipo de ejercicio de la ficha.
    path("fichas/<int:page_id>/patron/", audicion.anadir_patron, name="anadir_patron"),
    path(
        "fichas/<int:page_id>/ejercicios/<str:bloque_id>/patron/",
        audicion.editar_patron,
        name="editar_patron",
    ),
    # Rasgueos de ukelele (fase 132).
    path("fichas/<int:page_id>/rasgueo/", audicion.anadir_rasgueo, name="anadir_rasgueo"),
    path(
        "fichas/<int:page_id>/ejercicios/<str:bloque_id>/rasgueo/",
        audicion.editar_rasgueo,
        name="editar_rasgueo",
    ),
    # Partituras: riffs y arpegios nota a nota (fase 134).
    path("fichas/<int:page_id>/partitura/", audicion.anadir_partitura, name="anadir_partitura"),
    path(
        "fichas/<int:page_id>/ejercicios/<str:bloque_id>/partitura/",
        audicion.editar_partitura,
        name="editar_partitura",
    ),
    # Textos e imágenes entre los ejercicios (fase 142). `/imagen/` ya es el dictado con imagen.
    path("fichas/<int:page_id>/texto/", audicion.anadir_texto, name="anadir_texto"),
    path(
        "fichas/<int:page_id>/ejercicios/<str:bloque_id>/texto/",
        audicion.editar_texto,
        name="editar_texto",
    ),
    path("fichas/<int:page_id>/ilustracion/", audicion.anadir_imagen, name="anadir_imagen"),
    path(
        "fichas/<int:page_id>/ejercicios/<str:bloque_id>/ilustracion/",
        audicion.editar_imagen,
        name="editar_imagen",
    ),
    # Canciones y patrones enlazados en los dos sentidos (fase 132).
    path(
        "fichas/<int:page_id>/ejercicios/<str:bloque_id>/canciones/",
        enlaces.enlazar_cancion,
        name="enlazar_cancion",
    ),
    path("canciones/<int:page_id>/patrones/", enlaces.enlazar_patron, name="enlazar_patron"),
    path("enlaces/<int:pk>/quitar/", enlaces.quitar_enlace, name="quitar_enlace"),
    # El patrón suelto, para la capa «🎸 Patrones» del visor de letra (fase 137).
    path("enlaces/<int:pk>/visor/", enlaces.patron_en_el_visor, name="patron_en_el_visor"),
    # La canción encima del patrón (fase 153): dónde empieza para ese patrón.
    path("enlaces/<int:pk>/punto/", enlaces.guardar_punto, name="guardar_punto"),
    # Pistas de práctica del visor ChordPro (fase 82). El audio solo sale por
    # aquí: nginx cierra /media/pistas_practica/.
    path("pistas/recurso/<int:page_id>/subir/", pistas.pista_subir, name="pista_subir"),
    path("pistas/<int:pk>/audio/", pistas.pista_audio, name="pista_audio"),
    path("pistas/<int:pk>/guardar/", pistas.pista_guardar, name="pista_guardar"),
    path("pistas/<int:pk>/borrar/", pistas.pista_borrar, name="pista_borrar"),
    # Vídeos de renglón de la letra con acordes (fase 151). El fichero solo
    # sale por `video_ver`: nginx no entrega /media/videos_renglon/.
    path("videos/recurso/<int:page_id>/", videos.videos_de_recurso, name="videos_de_recurso"),
    path("videos/recurso/<int:page_id>/subir/", videos.video_subir, name="video_subir"),
    path("videos/<int:pk>/ver/", videos.video_ver, name="video_ver"),
    path("videos/<int:pk>/guardar/", videos.video_guardar, name="video_guardar"),
    path("videos/<int:pk>/borrar/", videos.video_borrar, name="video_borrar"),
    # Invitados de un libro (fase 151).
    path("libros/<int:libro_id>/invitar/", invitados.invitar, name="invitar_a_libro"),
    path("invitados/<int:pk>/quitar/", invitados.quitar_invitado, name="quitar_invitado"),
    # Guardar la letra con acordes desde el botón ✎ (artículo y visores).
    path(
        "letras/<int:page_id>/chordpro/",
        letras.guardar_chordpro,
        name="guardar_chordpro",
    ),
    # El PDF cortado al rango de un recorte. Es la unica via por la que sale
    # material de un documento restringido.
    path(
        "recortes/<int:pk>/pdf/",
        servido.pdf_del_recorte,
        name="pdf_del_recorte",
    ),
    # El documento entero, solo con sesion de profesor: para recortar hay que
    # ver el libro, no solo los trozos ya recortados.
    path(
        "recortar/<int:document_id>/pdf/",
        servido.pdf_para_recortar,
        name="pdf_para_recortar",
    ),

    # --- Flujo de importacion, de principio a fin y sin admin de Wagtail ---
    path("importar/", recortador.importar, name="importar"),
    path("importar/subir/", recortador.subir_pdf, name="subir_pdf"),
    path("importar/libro/", recortador.crear_libro, name="crear_libro"),

    path(
        "recortar/<int:document_id>/",
        recortador.recortador,
        name="recortador",
    ),
    path(
        "recortar/<int:document_id>/crear/",
        recortador.crear_recorte,
        name="crear_recorte",
    ),
    path(
        "recortar/<int:document_id>/lista/",
        recortador.lista_de_recortes,
        name="lista_de_recortes",
    ),
    path(
        "recortar/<int:document_id>/restriccion/",
        recortador.alternar_restriccion,
        name="alternar_restriccion",
    ),
    path(
        "recortes/<int:pk>/editar/",
        recortador.editar_recorte,
        name="editar_recorte",
    ),
    path(
        "recortes/<int:pk>/borrar/",
        recortador.borrar_recorte,
        name="borrar_recorte",
    ),
    path(
        "libros/<int:libro_id>/reordenar/",
        recortador.reordenar_libro,
        name="reordenar_libro",
    ),
]
