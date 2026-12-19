import json
import uuid

from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponse, JsonResponse, QueryDict
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_protect
from django.contrib import messages
from django.db.models import Count
from .models import ItemSection, LibraryItem, ReviewLog, SharedNote
from . import facets
from .libros import previsualizar_relleno, rellenar_para_sesion
from .session import (
    PROPORCION_NOVEDAD,
    TAMANO_SESION_POR_DEFECTO,
    clave_de_libro,
    construir_sesion,
    desambiguar_homonimos,
    filtrar_por_libros,
    sellar_novedad,
    facetas_disponibles,
    filtrar_por_facetas,
    precargar_dias_desde_repaso,
)


def _parse_uuid(raw):
    """UUID del cliente, o None. Un valor mal formado no debe reventar el POST."""
    try:
        return uuid.UUID(raw)
    except (ValueError, AttributeError, TypeError):
        return None


def _parse_level(raw):
    """Nivel de proficiency 0-4, o None si no es válido."""
    if raw is not None and str(raw).isdigit() and 0 <= int(raw) <= 4:
        return int(raw)
    return None


@login_required
def my_library_index(request):
    """
    Vista principal de la biblioteca del usuario.
    TINY VIEW: solo orquesta y renderiza.
    """
    all_items = LibraryItem.objects.filter(user=request.user).select_related(
        "content_type", "source_page"
    ).prefetch_related("tags")
    total_items = all_items.count()
    # Fase 94: los descartados siguen en el índice (un descarte es recuperable),
    # pero hasta ahora se pintaban igual que los vivos y no había forma de saber
    # cuáles eran. Medido el 2026-11-02: 80 de 134 elementos de CAGED.
    descartados = all_items.filter(descartado=True).count()
    show_all = request.GET.get("show_all")
    has_more = False
    items = all_items
    if not show_all and total_items > 6:
        items = all_items[:6]
        has_more = True

    return render(
        request,
        "my_library/index.html",
        {
            "items": items,
            "total_items": total_items,
            "has_more": has_more,
            "descartados": descartados,
        },
    )


@login_required
def add_to_library(request):
    """
    Endpoint HTMX para añadir item a biblioteca.
    TINY VIEW: lógica en el modelo (FAT MODEL).
    """
    if request.method == "POST":
        content_type_id = request.POST.get("content_type_id")
        object_id = request.POST.get("object_id")

        content_type = get_object_or_404(ContentType, id=content_type_id)
        content_object = content_type.get_object_for_this_type(pk=object_id)

        try:
            # Lógica en el modelo (FAT MODEL)
            source_page_id = request.POST.get("source_page_id")
            LibraryItem.add_to_library(
                request.user, content_object, source_page_id=source_page_id
            )

            # Renderizar botón actualizado (HTMX swap)
            return render(
                request,
                "my_library/partials/add_button.html",
                {
                    "content_object": content_object,
                    "content_type": content_type,
                    "in_library": True,
                    "user": request.user,
                },
            )
        except ValueError as e:
            # ScorePages no están permitidas en biblioteca personal
            return HttpResponse(
                f'<span class="text-error text-sm">{str(e)}</span>',
                status=400,
            )

    return HttpResponse(status=405)


@login_required
def remove_from_library(request, pk):
    """
    Endpoint HTMX para quitar item de biblioteca por ID.
    TINY VIEW: solo elimina y renderiza.
    """
    item = get_object_or_404(LibraryItem, pk=pk, user=request.user)
    content_object = item.content_object
    content_type = item.content_type
    item.delete()

    # Renderizar botón actualizado (HTMX swap)
    return render(
        request,
        "my_library/partials/add_button.html",
        {
            "content_object": content_object,
            "content_type": content_type,
            "in_library": False,
            "user": request.user,
        },
    )


@login_required
def remove_by_content(request):
    """
    Endpoint HTMX para quitar item de biblioteca por content_type y object_id.
    TINY VIEW: solo elimina y renderiza.
    """
    if request.method in ["POST", "DELETE"]:
        content_type_id = request.POST.get("content_type_id")
        object_id = request.POST.get("object_id")

        content_type = get_object_or_404(ContentType, id=content_type_id)
        content_object = content_type.get_object_for_this_type(pk=object_id)

        # Eliminar si existe
        LibraryItem.objects.filter(
            user=request.user,
            content_type=content_type,
            object_id=object_id,
        ).delete()

        # Renderizar botón actualizado (HTMX swap)
        return render(
            request,
            "my_library/partials/add_button.html",
            {
                "content_object": content_object,
                "content_type": content_type,
                "in_library": False,
                "user": request.user,
            },
        )

    return HttpResponse(status=405)


@login_required
def view_library_item(request, pk):
    """
    Vista fullscreen para ver un item de la biblioteca.
    TINY VIEW: lógica de obtención de documentos en el modelo (FAT MODEL).
    """
    item = get_object_or_404(LibraryItem, pk=pk, user=request.user)

    # Lógica en el modelo (FAT MODEL)
    item.mark_as_viewed()
    documents = item.get_documents()
    score_media = item.get_related_scorepage_media()

    return render(
        request,
        "my_library/viewer.html",
        {
            "item": item,
            "documents": documents,
            "score_media": score_media,
        },
    )


@login_required
def _songsterr_link_desde_back(request, back_url):
    """Enlace a Songsterr de la pagina desde la que se abrio el visor.

    El visor solo recibe el documento, que no sabe nada de Songsterr: el id vive
    en la BlogPage. Lo unico que las une es el `back`, asi que se resuelve esa
    ruta a una pagina de Wagtail y se le pide su enlace. Sin `back`, o si la ruta
    no corresponde a una pagina con ficha musical, no hay boton.
    """
    if not back_url:
        return None

    from urllib.parse import urlparse

    from django.http import Http404
    from wagtail.models import Site

    componentes = [c for c in urlparse(back_url).path.split("/") if c]
    if not componentes:
        return None

    site = Site.find_for_request(request)
    if site is None:
        return None

    try:
        resultado = site.root_page.specific.route(request, componentes)
    except Http404:
        return None

    return getattr(resultado.page, "songsterr_link", None)


@login_required
def view_content_object(request, content_type_id, object_id):
    content_type = get_object_or_404(ContentType, pk=content_type_id)
    model_class = content_type.model_class()
    if model_class is None:
        return HttpResponse(status=404)

    content_object = get_object_or_404(model_class, pk=object_id)

    item = LibraryItem(
        user=request.user,
        content_type=content_type,
        object_id=content_object.pk,
    )

    back_url = request.GET.get("back")
    if back_url and not url_has_allowed_host_and_scheme(
        back_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        back_url = None

    documents = item.get_documents()
    score_media = item.get_related_scorepage_media()

    return render(
        request,
        "my_library/viewer.html",
        {
            "item": item,
            "documents": documents,
            "score_media": score_media,
            "back_url": back_url,
            "songsterr_link": _songsterr_link_desde_back(request, back_url),
        },
    )


@login_required
def update_proficiency(request, pk):
    """
    Actualizar nivel de conocimiento de un item (via HTMX).
    TINY VIEW: solo actualiza y renderiza.
    """
    if request.method != "POST":
        return HttpResponse(status=405)

    item = get_object_or_404(LibraryItem, pk=pk, user=request.user)
    level = _parse_level(request.POST.get("level"))

    if level is not None:
        before = item.proficiency_level
        item.proficiency_level = level
        item.save(update_fields=["proficiency_level"])
        # Valorar desde el índice no es práctica: queda marcado como 'manual'
        # para que un futuro planificador pueda descartarlo.
        ReviewLog.log(
            item,
            source=ReviewLog.SOURCE_MANUAL,
            proficiency_before=before,
            proficiency_after=level,
        )

    # Renderizar partial con el slider actualizado
    response = render(
        request, "my_library/partials/proficiency_slider.html", {"item": item}
    )

    # Enviar evento HX-Trigger para que el cliente pueda reordenar la lista
    response["HX-Trigger"] = json.dumps(
        {
            "proficiencyUpdated": {
                "itemId": str(item.pk),
                "newLevel": item.proficiency_level,
            }
        }
    )

    return response


@login_required
@require_POST
def update_notes(request, pk):
    """Guarda las notas de práctica de un item.

    Es el camino de escritura del caso 'vi el vídeo una vez y apunté qué hay
    que hacer': después basta con leer la nota, sin volver a verlo.
    """
    item = get_object_or_404(LibraryItem, pk=pk, user=request.user)
    item.notes = request.POST.get("notes", "").strip()
    item.save(update_fields=["notes"])
    return HttpResponse(status=204)


@staff_member_required
@require_POST
def update_shared_note(request, pk):
    """Guarda la nota docente de un contenido. Solo profesorado.

    Se guarda contra el CONTENIDO, no contra el item de biblioteca: la escribe
    quien enseña y la ve todo el que estudie ese material, tenga o no el
    elemento en su propia biblioteca.
    """
    item = get_object_or_404(LibraryItem, pk=pk)
    if item.content_object is None:
        return HttpResponse(status=404)

    body = request.POST.get("body", "").strip()
    content_type = ContentType.objects.get_for_model(item.content_object)

    if body:
        SharedNote.objects.update_or_create(
            content_type=content_type,
            object_id=item.content_object.pk,
            defaults={"body": body, "author": request.user},
        )
    else:
        # Vaciarla es borrarla: no dejamos filas vacías por el camino.
        SharedNote.objects.filter(
            content_type=content_type, object_id=item.content_object.pk
        ).delete()

    return HttpResponse(status=204)


@staff_member_required
@require_POST
def update_item_title(request, pk):
    """
    Actualizar título del contenido subyacente (Document, Image, Embed).
    Solo para admin. HTMX endpoint.
    """
    item = get_object_or_404(LibraryItem, pk=pk)
    new_title = request.POST.get("title", "").strip()

    if not new_title:
        return HttpResponse(status=400)

    obj = item.content_object
    if obj and hasattr(obj, "title"):
        obj.title = new_title
        obj.save()
    elif obj and hasattr(obj, "name"):
        obj.name = new_title
        obj.save()

    return render(
        request,
        "my_library/partials/item_title.html",
        {"item": item, "is_admin": True},
    )


@staff_member_required
def suggest_tags(request):
    """
    Endpoint JSON para autocompletado de tags.
    Un solo vocabulario desde C37b: taggit. `MusicTag` ya no existe, así que
    tampoco hay nada que combinar.
    """
    from taggit.models import Tag as TaggitTag

    q = request.GET.get("q", "").strip().lower()
    if len(q) < 1:
        return JsonResponse([], safe=False)

    taggit_tags = list(
        TaggitTag.objects.filter(name__icontains=q)
        .values_list("name", flat=True)
        .order_by("name")[:15]
    )
    music_tags = []

    # Unir y deduplicar, mantener orden
    seen = set()
    combined = []
    for tag in taggit_tags + music_tags:
        if tag.lower() not in seen:
            seen.add(tag.lower())
            combined.append(tag)

    return JsonResponse(combined[:20], safe=False)


@staff_member_required
@require_POST
def update_item_tags(request, pk):
    """
    Actualizar tags del contenido subyacente (Document, Image).
    Solo para admin. HTMX endpoint.
    """
    item = get_object_or_404(LibraryItem, pk=pk)
    tags_str = request.POST.get("tags", "").strip()
    tag_names = [t.strip() for t in tags_str.split(",") if t.strip()]

    obj = item.content_object
    if obj and hasattr(obj, "tags"):
        # Document/Image: tags en el content_object
        obj.tags.clear()
        for tag_name in tag_names:
            obj.tags.add(tag_name)
    else:
        # Embed u otro sin tags: tags en el LibraryItem
        item.tags.clear()
        for tag_name in tag_names:
            item.tags.add(tag_name)

    return render(
        request,
        "my_library/partials/item_tags.html",
        {"item": item, "is_admin": True},
    )


def _tokens_de_sesion(unidades):
    """Unidades → `"12,s45,7"`.

    Una sección se marca con `s` delante porque los pk de las dos tablas se
    pisan. Los números pelados siguen siendo elementos, así que los enlaces
    antiguos siguen funcionando.
    """
    tokens = []
    for unidad in unidades:
        tipo, pk = unidad.clave_de_practica
        tokens.append(f"s{pk}" if tipo == "seccion" else str(pk))
    return ",".join(tokens)


def _url_de_vuelta(request):
    """Adónde se vuelve al salir del visor: a «empezar», con la misma selección.

    Antes se volvía a la lista completa con `show_all=1`, que en producción
    tardaba 8 s y pesaba 1,7 MB (medido el 2026-10-01). Lo que se quiere al
    acabar una sesión es poder lanzar otra, así que se vuelve al selector con
    las facetas con que se lanzó (`vuelta`). Se rehace con `QueryDict` y se
    pega a la ruta propia: el parámetro nunca puede sacar del sitio.
    """
    base = reverse("my_library:session_start")
    seleccion = QueryDict(request.GET.get("vuelta", "")).urlencode()
    return f"{base}?{seleccion}" if seleccion else base


@login_required
def study_session_view(request):
    """Renderiza study_viewer.html con la playlist de unidades."""
    crudos = [t.strip() for t in request.GET.get("items", "").split(",") if t.strip()]
    url_vuelta = _url_de_vuelta(request)

    secciones_pks = [int(t[1:]) for t in crudos if t.startswith("s") and t[1:].isdigit()]
    item_pks = [int(t) for t in crudos if t.isdigit()]

    if not crudos:
        return render(request, "my_library/study_viewer.html", {
            "playlist_json": "[]",
            "total_items": 0,
            "url_vuelta": url_vuelta,
        })

    por_pk = {
        i.pk: i for i in LibraryItem.objects.filter(pk__in=item_pks, user=request.user)
    }
    secciones = {
        s.pk: s
        for s in ItemSection.objects.filter(
            pk__in=secciones_pks, item__user=request.user
        ).select_related("item")
    }

    # Los homónimos se marcan sobre la sesión ENTERA, antes de recorrerla: si
    # se hiciera por elemento no habría con qué comparar.
    desambiguar_homonimos(list(por_pk.values()) + list(secciones.values()))

    # Se recorre `crudos` para respetar el orden que decidió el constructor.
    playlist = []
    for token in crudos:
        if token.startswith("s") and token[1:].isdigit():
            seccion = secciones.get(int(token[1:]))
            if seccion:
                playlist.append({
                    "pk": seccion.item_id,
                    "section": seccion.pk,
                    "title": seccion.get_content_title(),
                    "detalle": getattr(seccion, "desambiguador", ""),
                    "type": seccion.item.get_content_type_name(),
                    "icon": seccion.item.get_icon(),
                    "favorito": seccion.favorite,
                })
        elif token.isdigit():
            item = por_pk.get(int(token))
            if item:
                playlist.append({
                    "pk": item.pk,
                    "section": None,
                    "title": item.get_content_title(),
                    "detalle": getattr(item, "desambiguador", ""),
                    "type": item.get_content_type_name(),
                    "icon": item.get_icon(),
                    "favorito": item.favorite,
                })

    return render(request, "my_library/study_viewer.html", {
        "playlist_json": json.dumps(playlist),
        "total_items": len(playlist),
        "url_vuelta": url_vuelta,
    })


@login_required
def study_item_content(request, pk):
    """Devuelve el HTML del viewer para un item, o para una de sus secciones."""
    item = get_object_or_404(LibraryItem, pk=pk, user=request.user)

    seccion = None
    seccion_pk = request.GET.get("section", "")
    if str(seccion_pk).isdigit():
        seccion = item.sections.filter(pk=int(seccion_pk)).first()

    return render(request, "my_library/partials/study_item_content.html", {
        "item": item,
        "seccion": seccion,
        "secciones": item.sections.all(),
        "documents": item.get_documents(),
        "score_media": item.get_related_scorepage_media(),
    })


@login_required
@require_POST
def mark_viewed(request, pk):
    """Marca un item como visto (incrementa times_viewed)."""
    item = get_object_or_404(LibraryItem, pk=pk, user=request.user)
    item.mark_as_viewed()
    return HttpResponse(status=204)


def _seccion_del_usuario(request, pk):
    return get_object_or_404(ItemSection, pk=pk, item__user=request.user)


@login_required
@require_POST
def crear_seccion(request, pk):
    """Trocea un elemento largo desde el visor.

    El nombre manda; el localizador (páginas o segundos) es opcional y solo
    sirve para que el visor salte solo.
    """
    item = get_object_or_404(LibraryItem, pk=pk, user=request.user)
    nombre = request.POST.get("nombre", "").strip()
    if not nombre:
        return HttpResponse("Hace falta un nombre", status=400)

    def _entero(campo):
        valor = request.POST.get(campo, "")
        return int(valor) if str(valor).isdigit() else None

    siguiente = item.sections.count()
    ItemSection.objects.create(
        item=item,
        nombre=nombre[:200],
        orden=siguiente,
        pagina_desde=_entero("pagina_desde"),
        pagina_hasta=_entero("pagina_hasta"),
        segundo_desde=_entero("segundo_desde"),
        segundo_hasta=_entero("segundo_hasta"),
    )
    return render(
        request,
        "my_library/partials/secciones.html",
        {"item": item, "secciones": item.sections.all()},
    )


@login_required
@require_POST
def borrar_seccion(request, pk):
    """Borra una sección. Su historial se va con ella (CASCADE).

    Si era la última, el elemento vuelve a ser unidad de práctica por sí mismo.
    """
    seccion = _seccion_del_usuario(request, pk)
    item = seccion.item
    seccion.delete()
    return render(
        request,
        "my_library/partials/secciones.html",
        {"item": item, "secciones": item.sections.all()},
    )


@login_required
@require_POST
def log_review(request, pk):
    """Registra un repaso completo desde el visor de estudio.

    Hace las tres cosas en un solo round trip: graba el ReviewLog, actualiza
    el nivel y marca el item como visto. El ReviewLog es el objetivo; los
    otros dos son los contadores que ya existían.
    """
    item = get_object_or_404(LibraryItem, pk=pk, user=request.user)

    # Si el repaso fue de una sección, el nivel que se mueve es el de la
    # sección, no el del elemento: es el punto entero de trocear.
    seccion = None
    seccion_pk = request.POST.get("section", "")
    if str(seccion_pk).isdigit():
        seccion = item.sections.filter(pk=int(seccion_pk)).first()

    valorado = seccion or item
    before = valorado.proficiency_level
    after = _parse_level(request.POST.get("level"))
    session_uuid = _parse_uuid(request.POST.get("session_uuid"))

    duration_raw = request.POST.get("duration_seconds", "")
    duration_seconds = int(duration_raw) if str(duration_raw).isdigit() else None

    # Volver atrás en la sesión y valorar otra vez CORRIGE la nota, no añade
    # un repaso: la unidad se practicó una vez. Dos filas el mismo día harían
    # creer al planificador que salió dos veces (`plazos.plazo_en_dias`).
    anterior = _repaso_de_esta_sesion(item, seccion, session_uuid)
    if anterior is not None:
        if after is not None:
            valorado.proficiency_level = after
            valorado.save(update_fields=["proficiency_level"])
            anterior.proficiency_after = after
        if duration_seconds is not None:
            anterior.duration_seconds = min(
                (anterior.duration_seconds or 0) + duration_seconds,
                ReviewLog.MAX_DURATION_SECONDS,
            )
        anterior.save(update_fields=["proficiency_after", "duration_seconds"])
        return HttpResponse(status=204)

    if after is not None:
        valorado.proficiency_level = after
        valorado.save(update_fields=["proficiency_level"])

    item.mark_as_viewed()

    ReviewLog.log(
        item,
        section=seccion,
        source=ReviewLog.SOURCE_STUDY,
        proficiency_before=before,
        proficiency_after=after,
        duration_seconds=duration_seconds,
        session_uuid=session_uuid,
    )

    return HttpResponse(status=204)


def _repaso_de_esta_sesion(item, seccion, session_uuid):
    """El repaso que esta sesión de estudio ya grabó de la unidad, o None."""
    if session_uuid is None:
        return None
    return (
        ReviewLog.objects.filter(
            item=item,
            section=seccion,
            session_uuid=session_uuid,
            source=ReviewLog.SOURCE_STUDY,
        )
        .order_by("-reviewed_at")
        .first()
    )


@login_required
@require_POST
def anular_repaso(request, pk):
    """Quita la valoración que esta sesión le puso a una unidad.

    Para el toque sin querer: se valoró lo que no se quería valorar. Se borra
    la fila de ESTA sesión y la unidad vuelve al nivel que tenía; los repasos
    de otros días no se tocan. Sin fila que quitar no hace nada.
    """
    item = get_object_or_404(LibraryItem, pk=pk, user=request.user)
    seccion = None
    seccion_pk = request.POST.get("section", "")
    if str(seccion_pk).isdigit():
        seccion = item.sections.filter(pk=int(seccion_pk)).first()

    repaso = _repaso_de_esta_sesion(
        item, seccion, _parse_uuid(request.POST.get("session_uuid"))
    )
    if repaso is None:
        return JsonResponse({"ok": True, "anulado": False})

    valorado = seccion or item
    if repaso.proficiency_before is not None:
        valorado.proficiency_level = repaso.proficiency_before
        valorado.save(update_fields=["proficiency_level"])
    repaso.delete()

    # `mark_as_viewed` contó esta vez: se descuenta, y la fecha vuelve a ser la
    # del repaso anterior (o ninguna, si este era el primero).
    previo = item.reviews.order_by("-reviewed_at").first()
    item.times_viewed = max(item.times_viewed - 1, 0)
    item.last_viewed = previo.reviewed_at if previo else None
    item.save(update_fields=["times_viewed", "last_viewed"])
    return JsonResponse({"ok": True, "anulado": True, "nivel": valorado.proficiency_level})


@staff_member_required
def manage_tags(request):
    """Página de gestión de taggit tags con conteo de uso."""
    from taggit.models import Tag

    tags = Tag.objects.annotate(
        usage_count=Count("taggit_taggeditem_items")
    ).order_by("name")
    return render(request, "my_library/manage_tags.html", {"tags": tags})


@staff_member_required
@require_POST
def merge_tags(request):
    """Fusiona tags seleccionados en un tag objetivo.
    Uses atomic transaction + bulk update to prevent data loss.
    """
    from taggit.models import Tag, TaggedItem
    from django.db import transaction

    source_pks = [int(pk) for pk in request.POST.getlist("source_pks") if pk.isdigit()]
    target_pk_str = request.POST.get("target_pk", "")
    if not target_pk_str.isdigit():
        messages.error(request, "Tag objetivo no válido.")
        return redirect("my_library:manage_tags")

    target_pk = int(target_pk_str)
    target = get_object_or_404(Tag, pk=target_pk)
    sources = Tag.objects.filter(pk__in=source_pks).exclude(pk=target_pk)

    merged_count = 0
    with transaction.atomic():
        for source in sources:
            # Snapshot all tagged items for this source into a list
            # to avoid queryset re-evaluation during mutation
            tagged_items = list(TaggedItem.objects.filter(tag=source))
            for item in tagged_items:
                exists = TaggedItem.objects.filter(
                    tag=target, content_type=item.content_type, object_id=item.object_id
                ).exists()
                if not exists:
                    item.tag = target
                    item.save()
                else:
                    item.delete()

            # Verify all items moved before deleting source tag
            remaining = TaggedItem.objects.filter(tag=source).count()
            if remaining > 0:
                raise RuntimeError(
                    f"Merge safety check failed: {remaining} items still on "
                    f'"{source.name}" after reassignment. Aborting.'
                )
            source.delete()
            merged_count += 1

    if merged_count:
        messages.success(
            request,
            f"{merged_count} tag(s) fusionado(s) en \"{target.name}\".",
        )
    else:
        messages.warning(request, "No se fusionó ningún tag.")

    return redirect("my_library:manage_tags")


def _seleccion_de(request):
    """Lee la selección de facetas de la query: `?instrumento=guitarra&...`."""
    seleccion = {}
    for faceta in facets.FACETAS_DE_FILTRO:
        valores = [v for v in request.GET.getlist(faceta) if v.strip()]
        if valores:
            seleccion[faceta] = valores
    return seleccion


def _items_del_usuario(user):
    """Los elementos del usuario que pueden entrar en una sesión.

    Los descartados quedan fuera: siguen existiendo —con su historial y sus
    notas— pero el principal dijo que no se los ofrezcan más. Se siguen viendo
    en el índice de la biblioteca, así que un descarte es recuperable.
    """
    # `sections`: montar la sesión mira las secciones de cada elemento.
    return LibraryItem.objects.filter(user=user, descartado=False).select_related(
        "content_type", "source_page"
    ).prefetch_related("tags", "sections")


def _objetivos_de(request):
    """Los libros elegidos en la pantalla de empezar: `?libro=<page_id>`.

    Solo cuentan los que el usuario tiene puestos como objetivo activo: la
    pantalla ofrece esos chips y no otros, así que un id de fuera se ignora en
    vez de dar error.
    """
    from my_library.models import LibraryGoal

    pedidos = {p for p in request.GET.getlist("libro") if p.isdigit()}
    if not pedidos:
        return []
    return [
        o
        for o in LibraryGoal.objects.filter(
            user=request.user, activo=True
        ).select_related("libro")
        if str(o.libro_id) in pedidos
    ]


def _chips_de_objetivo(request, items):
    """Un chip por objetivo activo, con cuántos elementos tiene ya y si está
    elegido. Se arma en la vista porque la plantilla no puede resolverlo."""
    from my_library.models import LibraryGoal
    from my_library.session import _libro_de, clave_de_libro

    elegidos = {o.libro_id for o in _objetivos_de(request)}
    objetivos = LibraryGoal.objects.filter(
        user=request.user, activo=True
    ).select_related("libro").order_by("created_at", "pk")

    chips = []
    for o in objetivos:
        clave = clave_de_libro(o.libro)
        chips.append(
            {
                "id": o.libro_id,
                "titulo": o.libro.title,
                "cuantos": sum(1 for i in items if _libro_de(i) == clave),
                "seleccionado": o.libro_id in elegidos,
            }
        )
    return chips


def _claves_elegidas(request):
    from my_library.session import clave_de_libro

    return [clave_de_libro(o.libro) for o in _objetivos_de(request)]


def _incluir_nuevos(request):
    """¿Entra material sin practicar en la sesión? Por defecto sí: `?nuevos=0`
    lo apaga.

    El formulario manda un `hidden` con `0` delante de la casilla, así que
    marcada llegan los dos valores y manda el último. Sin el `hidden`, una
    casilla desmarcada no manda NADA y sería indistinguible de entrar a la
    pantalla por primera vez, que es justo el caso donde el valor por defecto
    tiene que ser "sí".
    """
    valores = request.GET.getlist("nuevos")
    return valores[-1] != "0" if valores else True


@login_required
def session_start(request):
    """Selector para arrancar una sesión: instrumento, concepto, estilo…

    Es la petición original: "digo el instrumento y algún concepto y que me
    filtre lo que tengo para repasar". Imposible hasta tener facetas, porque
    nada decía qué etiqueta ERA un instrumento.
    """
    items = list(_items_del_usuario(request.user))
    seleccion = _seleccion_de(request)

    # Se arma aquí con el flag `seleccionado` ya resuelto: mirar si un valor
    # está en un dict-de-conjuntos no se puede hacer en una plantilla Django
    # sin inventarse un filtro.
    facetas_ui = [
        {
            "nombre": faceta,
            "valores": [
                {
                    "valor": valor,
                    "cuantos": cuantos,
                    "seleccionado": valor in seleccion.get(faceta, []),
                }
                for valor, cuantos in valores
            ],
        }
        for faceta, valores in facetas_disponibles(items).items()
    ]

    return render(
        request,
        "my_library/session_start.html",
        {
            "facetas": facetas_ui,
            "objetivos": _chips_de_objetivo(request, items),
            "total_biblioteca": len(items),
            "tamano_sesion": TAMANO_SESION_POR_DEFECTO,
            **_resumen_de_la_pantalla(request, items),
        },
    )


def _resumen_de_la_pantalla(request, items):
    """La vista previa de «empezar», con lo elegido en la URL.

    Sin filtro también se calcula. El 2026-10-02 se quitó por cara y volvió
    el mismo día, al dejar de leer cada elemento de uno en uno: sin filtro
    pasó de 160 consultas a 37.
    """
    return _resumen_seleccion(
        items,
        _seleccion_de(request),
        _claves_elegidas(request),
        user=request.user,
        solo_libros=[o.libro_id for o in _objetivos_de(request)],
        incluir_nuevos=_incluir_nuevos(request),
    )


def _resumen_seleccion(
    items, seleccion, claves=None, user=None, solo_libros=None, incluir_nuevos=True
):
    """La sesión que se va a servir de verdad, no la que hay ahora.

    El libro estrecha primero y las facetas después: es Y entre los dos.

    **Incluye lo que la creación perezosa va a crear al empezar.** Sin esto la
    vista previa enseñaba el estado actual y el lanzamiento servía otra cosa:
    el principal veía "1 elemento nuevo" y recibía 3 (2026-08-28). Los
    candidatos van sin guardar; `construir_sesion` los trata igual que a los
    reales, así que la previsualización usa el MISMO código que el lanzamiento
    en vez de una aproximación.
    """
    pendientes = []
    if user is not None and incluir_nuevos:
        pendientes = previsualizar_relleno(
            user,
            round(TAMANO_SESION_POR_DEFECTO * PROPORCION_NOVEDAD),
            seleccion=seleccion,
            solo_libros=solo_libros,
        )

    coincidencias = filtrar_por_libros(list(items) + pendientes, claves)
    coincidencias = filtrar_por_facetas(coincidencias, seleccion)
    sesion = desambiguar_homonimos(
        construir_sesion(
            coincidencias,
            tamano=TAMANO_SESION_POR_DEFECTO,
            incluir_nuevos=incluir_nuevos,
        )
    )
    precargar_dias_desde_repaso(sesion)
    return {
        "coincidencias": len(coincidencias),
        "sesion": sesion,
        "por_crear": len(pendientes),
        "hay_seleccion": bool(seleccion) or bool(claves),
        "incluir_nuevos": incluir_nuevos,
        # Solo repaso y aun así nada que repasar: todo lo que casa está sin
        # tocar. Sin esto la pantalla decía "nada casa con esa combinación",
        # que es falso —casan, pero ninguno ha entrado nunca en rotación— y
        # mandaba a quitar facetas en vez de a marcar la casilla.
        "todo_sin_tocar": bool(coincidencias) and not sesion and not incluir_nuevos,
    }


@login_required
def session_count(request):
    """Recuento en vivo mientras se eligen facetas. Endpoint HTMX."""
    items = list(_items_del_usuario(request.user))
    return render(
        request,
        "my_library/partials/session_count.html",
        {
            "tamano_sesion": TAMANO_SESION_POR_DEFECTO,
            **_resumen_de_la_pantalla(request, items),
        },
    )


@login_required
def session_launch(request):
    """Construye la sesión con las facetas elegidas y abre el visor."""
    # Si hay un libro como objetivo y la biblioteca se ha quedado sin material
    # sin tocar, se crean los siguientes del libro ANTES de armar la sesión.
    # Es la creación perezosa: hasta que un elemento no toca, no existe.
    # La selección se lee ANTES de crear: desde el 2026-08-26 el filtro frena
    # también la creación, para no acumular material sin tocar de los libros
    # que hoy no se están estudiando.
    # «Todo lo pendiente» lanza sin filtro aunque haya chips marcados, pero
    # respeta la casilla de nuevos: es el mismo formulario.
    todo = request.GET.get("todo") == "1"
    seleccion = {} if todo else _seleccion_de(request)
    objetivos = [] if todo else _objetivos_de(request)
    incluir_nuevos = _incluir_nuevos(request)
    # Con la novedad apagada no se crea nada: la creación perezosa existe para
    # alimentar la cuota de novedad, y si esa cuota es cero, crear material
    # sería dejarlo en la biblioteca sin que nadie lo haya pedido.
    if incluir_nuevos:
        rellenar_para_sesion(
            request.user,
            round(TAMANO_SESION_POR_DEFECTO * PROPORCION_NOVEDAD),
            seleccion=seleccion,
            solo_libros=[o.libro_id for o in objetivos],
        )

    items = list(_items_del_usuario(request.user))

    coincidencias = filtrar_por_libros(
        items, [clave_de_libro(o.libro) for o in objetivos]
    )
    coincidencias = filtrar_por_facetas(coincidencias, seleccion)
    if not coincidencias:
        messages.warning(request, "No hay elementos que casen con esa selección.")
        return redirect(f"{reverse('my_library:session_start')}?{request.GET.urlencode()}")

    tamano_raw = request.GET.get("size", "")
    tamano = int(tamano_raw) if tamano_raw.isdigit() else TAMANO_SESION_POR_DEFECTO
    sesion = construir_sesion(
        coincidencias, tamano=tamano, incluir_nuevos=incluir_nuevos
    )
    if not sesion:
        messages.warning(
            request,
            "Todo lo que casa con esa selección está sin tocar. Marca "
            "«incluir elementos nuevos» para empezar con ello.",
        )
        return redirect(f"{reverse('my_library:session_start')}?{request.GET.urlencode()}")

    # Se anota qué objetivos han aportado novedad, que es lo que hace rotar el
    # turno. Al LANZAR y no al previsualizar: mirar la vista previa no es haber
    # estudiado, y si contara, abrir la pantalla movería el turno sin más.
    sellar_novedad(request.user, sesion)

    # La selección viaja con la sesión para volver a ella al terminar.
    # Tras «todo lo pendiente» se vuelve sin filtro, que es lo que se usó.
    seleccion_usada = request.GET.copy()
    if todo:
        seleccion_usada = QueryDict(mutable=True)
        seleccion_usada.setlist("nuevos", request.GET.getlist("nuevos"))
    vuelta = (
        urlencode({"vuelta": seleccion_usada.urlencode()}) if seleccion_usada else ""
    )
    return redirect(
        f"{reverse('my_library:study_session')}?items={_tokens_de_sesion(sesion)}"
        + (f"&{vuelta}" if vuelta else "")
    )


@login_required
@require_POST
def descartar_item(request, pk):
    """Saca un elemento de la lista de estudio para siempre.

    El caso que lo pide: el objetivo de un libro mete una imagen que resulta ser
    decoración. No se borra la fila — con creación perezosa el objetivo la
    recrearía en la siguiente sesión — se marca. Y el historial se queda: si
    llegó a practicarse, su `ReviewLog` y sus notas siguen ahí.
    """
    item = get_object_or_404(LibraryItem, pk=pk, user=request.user)
    item.descartado = True
    item.save(update_fields=["descartado"])
    return JsonResponse({"ok": True, "descartado": True})


@login_required
@require_POST
def recuperar_item(request, pk):
    """Deshace un descarte.

    Existe desde que descartar se puede hacer con dos teclas (2026-08-29). Con
    el menú eran tres pasos deliberados y no hacía falta; con un atajo, una
    acción irreversible a dos pulsaciones de una tecla común es una trampa.
    """
    item = get_object_or_404(LibraryItem, pk=pk, user=request.user)
    item.descartado = False
    item.save(update_fields=["descartado"])
    return JsonResponse({"ok": True, "descartado": False})


@login_required
@require_POST
def marcar_favorito(request, pk):
    """Pone o quita la estrella de lo que se está practicando (fase 90).

    Un favorito entra en todas las sesiones hasta que se quite (ver
    `session.construir_sesion`). Con `section` se marca la sección y no el
    elemento: el favorito va en la unidad que sale en la sesión.

    El visor manda el estado que quiere (`favorito=1` o `0`), no «dale la
    vuelta»: con dos toques rápidos y la primera respuesta aún en vuelo, un
    alternar dejaría la base al revés de lo que enseña la estrella.
    """
    item = get_object_or_404(LibraryItem, pk=pk, user=request.user)
    quiero = request.POST.get("favorito")
    if quiero not in ("0", "1"):
        return HttpResponse("favorito tiene que ser 0 o 1", status=400)

    unidad = item
    seccion_pk = request.POST.get("section", "")
    if str(seccion_pk).isdigit():
        unidad = get_object_or_404(ItemSection, pk=int(seccion_pk), item=item)

    unidad.favorite = quiero == "1"
    unidad.save(update_fields=["favorite"])
    return JsonResponse({"ok": True, "favorito": unidad.favorite})


@login_required
def contexto_item(request, pk):
    """De dónde sale este elemento en el libro. Endpoint JSON para la ventana.

    Ventana emergente y no navegación, a propósito: estás practicando a pantalla
    completa y irte a otra página rompe la sesión. El enlace al capítulo va
    dentro, para cuando quieras el capítulo entero.
    """
    from my_library.libros import contexto_en_el_libro

    item = get_object_or_404(LibraryItem, pk=pk, user=request.user)
    texto, titulo, url = contexto_en_el_libro(item)
    return JsonResponse(
        {"texto": texto, "capitulo": titulo, "url": url}
    )


@login_required
@require_POST
def alternar_objetivo(request, page_id):
    """Fija o quita un libro como objetivo de estudio.

    Fijarlo NO crea ni un elemento: eso lo hace la cola cuando le toca
    (`libros.rellenar_para_sesion`). Quitarlo tampoco borra nada de lo que ya
    hayas practicado — el objetivo es la intención, no el material.
    """
    from wagtail.models import Page

    from my_library.libros import progreso
    from my_library.models import LibraryGoal

    libro = get_object_or_404(Page, pk=page_id)
    objetivo = LibraryGoal.objects.filter(user=request.user, libro=libro).first()
    if objetivo:
        objetivo.delete()
        activo = False
    else:
        LibraryGoal.objects.create(user=request.user, libro=libro)
        activo = True

    tocados, totales = progreso(request.user, libro.specific)
    return render(
        request,
        "my_library/partials/boton_objetivo.html",
        {
            "libro": libro,
            "objetivo_activo": activo,
            "progreso_tocados": tocados,
            "progreso_totales": totales,
        },
    )


@login_required
def students_picker(request):
    """La lista de alumnado del diálogo de bibliotecas, servida al abrirlo.

    Existe para sacar los correos del HTML de cada artículo (2026-09-16). El
    diálogo se incluye una vez por botón de biblioteca, así que la lista
    viajaba 28 veces en un artículo con vídeos: 591 correos y 736 KB, contra
    los 80 KB de un visitante, sin que nadie lo hubiera abierto.

    **Devuelve solo el alumnado de los grupos que imparte quien pregunta**, y
    nada a quien no imparte ninguno. La comprobación es aquí y no en la
    plantilla: una URL es una puerta, y quien la llame a mano tiene que
    encontrarse la misma cerradura que tenía el diálogo.
    """
    from clases.models import Enrollment, Group, Student

    grupos = list(Group.del_profesor(request.user)) if request.user.is_staff else []
    if not grupos:
        # 403 y no una lista vacía: son cosas distintas y conviene que se note.
        return HttpResponse(
            "<p class='text-sm text-error p-2'>No tienes grupos a tu cargo.</p>",
            status=403,
        )

    alumnado = (
        Enrollment.objects.filter(group__in=grupos, is_active=True)
        .select_related("user", "group")
        .order_by("group__name", "user__name")
    )
    if not alumnado.exists():
        alumnado = (
            Student.objects.filter(group__in=grupos)
            .select_related("user", "group")
            .order_by("group__name", "user__name")
        )

    return render(
        request,
        "my_library/partials/students_list.html",
        {
            "all_students": alumnado,
            # Lo usan los `onchange` de cada casilla para hablar con su diálogo.
            "modal_id": request.GET.get("modal_id", ""),
        },
    )


@login_required
@require_POST
def alternar_recorte_del_libro(request, page_id, recorte_id):
    """Enciende o apaga un recorte de un libro para el estudio (fase 152).

    Sin `para`, decide el usuario para sí. Con `para=<pk del libro del grupo>`,
    decide un profesor para ese grupo. Apagar no quita el recorte del libro ni
    de las clases: solo deja de salir a repasar.

    Devuelve JSON y no un fragmento: el interruptor vive en dos sitios a la vez
    —la fila y la ventana del vistazo— y los dos se ponen al día con el mismo
    dato.
    """
    from wagtail.models import Page

    from cms.visibilidad import check_page_visibility
    from my_library import libros

    libro = get_object_or_404(Page.objects.live(), pk=page_id).specific
    if check_page_visibility(libro, request) is not None:
        return HttpResponse(status=404)

    capitulos = libros.capitulos_de(libro)
    recorte = next(
        (c for c in capitulos if libros._es_recorte(c) and c.pk == recorte_id), None
    )
    if recorte is None:
        return HttpResponse(status=404)

    group_book = None
    para = request.POST.get("para") or ""
    if para:
        from clases.models import GroupBook
        from martina_bescos_app.users.permisos import es_profesor, grupo_del_profesor

        if not para.isdigit() or not es_profesor(request.user):
            return HttpResponse(status=404)
        group_book = get_object_or_404(GroupBook, pk=int(para), libro_id=libro.pk)
        # 404 si no le da clase, como en el resto de pantallas de grupo.
        grupo_del_profesor(request.user, group_book.group_id, incluir_plantillas=True)

    libros.anotar_estudio(request.user, libro, capitulos, group_book)
    quiero = request.POST.get("encendido")
    quiero = (quiero == "1") if quiero in ("0", "1") else not recorte.para_estudiar

    if group_book is not None:
        from clases import libros_de_grupo

        libros_de_grupo.fijar_para_estudiar(group_book, recorte, recorte, quiero)
    else:
        libros.fijar_estudio(request.user, libro, recorte, quiero)

    encendidos, total = libros.anotar_estudio(request.user, libro, capitulos, group_book)
    return JsonResponse(
        {
            "encendido": recorte.para_estudiar,
            "apagado_por_el_grupo": recorte.apagado_por_el_grupo,
            "encendidos": encendidos,
            "total": total,
        }
    )
