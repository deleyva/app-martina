"""La tarjeta de un PDF adjunto con el PDF restringido (2026-12-11).

Lo que se rompía: en las canciones del coro, siete de ocho partituras están
marcadas «solo por recorte» por sus derechos. Su URL de Wagtail da 404 a todo
el mundo, y la tarjeta la usaba para la vista previa y para los botones de
abrir y bajar, así que la vista previa decía «Error loading preview».

Lo que fija:

- Cada URL de PDF que la página entrega a quien la mira (vista previa, abrir,
  bajar) se abre para esa misma persona. Es la afirmación universal: se
  comprueba para las tres clases de visita y los dos tipos de PDF.
- El profesorado ve la vista previa del restringido por `pdf_para_recortar`.
- Sin ser profesor, el restringido enseña el candado y no ofrece ninguna URL
  del PDF entero: ni la de Wagtail (que da 404) ni la del profesorado.
- Un PDF sin restringir sigue exactamente como antes.
"""

import re
from html import unescape

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from wagtail.documents.models import Document
from wagtail.models import Collection, Site

from musica.models import DocumentoRestringido, MusicLibraryIndexPage, RecursoPage

User = get_user_model()

PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF"


@override_settings(ALLOWED_HOSTS=["*"])
class VistaPreviaRestringidaTest(TestCase):
    def setUp(self):
        if not Collection.objects.exists():
            Collection.add_root(name="Root")
        self.sitio = Site.objects.get(is_default_site=True)
        biblioteca = MusicLibraryIndexPage(title="Biblioteca", slug="biblio-vprev")
        self.sitio.root_page.add_child(instance=biblioteca)
        biblioteca.save_revision().publish()
        self.biblioteca = biblioteca

        self.profe = User.objects.create_user(
            email="profe-vprev@example.com", password="x123456789", is_staff=True
        )
        self.alumna = User.objects.create_user(
            email="alumna-vprev@example.com", password="x123456789"
        )

    def _pagina_con(self, documento, slug):
        pagina = RecursoPage(
            title=f"Canción {slug}",
            slug=slug,
            date="2026-12-11",
            intro="x",
            attachments=[("pdf_score", {"pdf_file": documento})],
        )
        self.biblioteca.add_child(instance=pagina)
        pagina.save_revision().publish()
        return RecursoPage.objects.get(pk=pagina.pk)

    def _documento(self, nombre, restringido):
        documento = Document.objects.create(
            title=nombre, file=SimpleUploadedFile(f"{nombre}.pdf", PDF)
        )
        if restringido:
            DocumentoRestringido.objects.create(documento=documento, motivo="derechos")
        return documento

    def _como(self, quien):
        self.client.logout()
        if quien:
            self.client.force_login(quien)

    def _html(self, pagina):
        r = self.client.get(pagina.url, follow=True, HTTP_HOST=self.sitio.hostname)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    @staticmethod
    def _urls_de_pdf(html, documento):
        """Las URL del PDF entero que la página le ofrece a quien la mira."""
        candidatas = re.findall(r'data-pdf-url="([^"]*)"', html)
        candidatas += re.findall(r'<a href="([^"]*)" (?:target="_blank"|download)', html)
        entera = reverse("musica:pdf_para_recortar", args=[documento.pk])
        return sorted(
            {unescape(u) for u in candidatas if u and (u == documento.url or u == entera)}
        )

    def test_cada_url_de_pdf_que_entrega_la_pagina_se_abre_para_quien_la_mira(self):
        visitas = {"sin sesión": None, "alumna": self.alumna, "profe": self.profe}
        for restringido in (True, False):
            documento = self._documento(f"partitura-{restringido}", restringido)
            pagina = self._pagina_con(documento, f"cancion-vprev-{restringido}")
            for nombre, quien in visitas.items():
                with self.subTest(restringido=restringido, visita=nombre):
                    self._como(quien)
                    urls = self._urls_de_pdf(self._html(pagina), documento)
                    for url in urls:
                        r = self.client.get(url)
                        self.assertIn(
                            r.status_code, (200, 302), f"{url} da {r.status_code}"
                        )
                    # Quien puede ver el PDF tiene al menos una vista previa.
                    if not restringido or quien is self.profe:
                        self.assertTrue(urls, "la tarjeta no ofrece ningún PDF")

    def test_el_profesorado_ve_la_vista_previa_del_restringido(self):
        documento = self._documento("jamaica", restringido=True)
        pagina = self._pagina_con(documento, "jamaica-vprev")
        self._como(self.profe)
        html = self._html(pagina)

        entera = reverse("musica:pdf_para_recortar", args=[documento.pk])
        self.assertIn(f'data-pdf-url="{entera}"', html)
        self.assertNotIn(f'data-pdf-url="{documento.url}"', html)
        self.assertNotIn("🔒", html)
        r = self.client.get(entera)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(b"".join(r.streaming_content).startswith(b"%PDF"))

    def test_sin_ser_profesor_el_restringido_ensena_el_candado(self):
        documento = self._documento("city", restringido=True)
        pagina = self._pagina_con(documento, "city-vprev")
        for quien in (None, self.alumna):
            with self.subTest(visita=quien):
                self._como(quien)
                html = self._html(pagina)
                self.assertIn("🔒", html)
                self.assertIn("se ve en clase", html)
                self.assertNotIn(documento.url, html)
                self.assertNotIn(
                    reverse("musica:pdf_para_recortar", args=[documento.pk]), html
                )
                self.assertNotIn("pdf-canvas-blog-", html)

    def test_un_pdf_abierto_sigue_como_antes(self):
        documento = self._documento("gaudete", restringido=False)
        pagina = self._pagina_con(documento, "gaudete-vprev")
        for quien in (None, self.profe):
            with self.subTest(visita=quien):
                self._como(quien)
                html = self._html(pagina)
                self.assertIn(f'data-pdf-url="{documento.url}"', html)
                self.assertIn(f'<a href="{documento.url}" target="_blank"', html)
                self.assertIn(f'<a href="{documento.url}" download class=', html)
                self.assertNotIn("🔒", html)
