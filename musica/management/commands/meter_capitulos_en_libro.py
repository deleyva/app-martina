"""Mete dentro de un libro de estudio las canciones que solo existen para él.

**Para qué.** La pantalla principal lista las hijas DIRECTAS del índice de
recursos musicales. Un libro de estudio guarda referencias, no hijas, así que
sus canciones seguían colgando del índice y salían sueltas en la pantalla
principal, además de dentro del libro. Con el repertorio del coro eso era ruido
(decisión del principal, 2026-12-11).

**Qué mueve y qué no.** Solo los capítulos que son `RecursoPage` y cuelgan
directamente del índice: los que ensucian la pantalla principal. Lo que ya vive
dentro de otro libro se deja donde está, y las referencias del libro no se
tocan: el orden y el material siguen saliendo de `capitulos`.

Mover cambia la URL. Las redirecciones las crea Wagtail solo en `Page.move()`
(WAGTAILREDIRECTS_AUTO_CREATE), como en `agrupar_repertorio_luciernaga`.
Relanzarlo no hace nada: una vez dentro, la página ya no cuelga del índice.
"""
from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from musica.models import LibroDeEstudioPage, MusicLibraryIndexPage, RecursoPage


class Command(BaseCommand):
    help = "Mete dentro de un libro de estudio sus canciones sueltas en el índice."

    def add_arguments(self, parser):
        parser.add_argument("libro", help="Slug o id del libro de estudio.")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        clave = options["libro"]
        filtro = {"pk": int(clave)} if clave.isdigit() else {"slug": clave}
        libros = list(LibroDeEstudioPage.objects.filter(**filtro))
        if len(libros) != 1:
            raise CommandError(f"Hay {len(libros)} libros de estudio con {filtro}; tiene que haber uno.")
        libro = libros[0]

        a_mover = []
        for capitulo in libro.paginas_referenciadas():
            if not isinstance(capitulo, RecursoPage):
                continue
            padre = capitulo.get_parent().specific
            if isinstance(padre, MusicLibraryIndexPage):
                a_mover.append(capitulo)

        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN — no se mueve nada"))
        self.stdout.write(f"Libro: [{libro.pk}] {libro.title}")
        for pagina in a_mover:
            self.stdout.write(f"  [{pagina.pk}] {pagina.title}")
        if not a_mover:
            self.stdout.write(self.style.SUCCESS("Nada que mover."))
            return
        if not dry_run:
            with transaction.atomic():
                for pagina in a_mover:
                    # Instancias frescas en cada vuelta: treebeard decide la ruta
                    # del hijo nuevo con `numchild` del destino, y el de la vuelta
                    # anterior ya no vale.
                    destino = LibroDeEstudioPage.objects.get(pk=libro.pk)
                    RecursoPage.objects.get(pk=pagina.pk).move(destino, pos="last-child")
        verbo = "Se moverían" if dry_run else "Movidas"
        self.stdout.write(self.style.SUCCESS(f"{verbo} {len(a_mover)} páginas."))
