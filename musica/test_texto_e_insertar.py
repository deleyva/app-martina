"""Texto con formato en las fichas y el «+» entre bloques (fase 143).

Fija:

- C1022: el texto se guarda como texto enriquecido de Wagtail con siete opciones
  (h2, h3, negrita, cursiva, las dos listas y el enlace), y lo demás no llega a
  la base aunque se mande a mano.
- C1023: el admin (Draftail) lee lo mismo que escribe la ficha.
- C1024: un texto llano de la fase 142 no pierde nada.
- C1026: el «+» mete el bloque en su hueco sin tocar los demás (Anti-A).
- C1027: un solo panel con los ocho formularios, y un hueco por sitio.
- C1028: si añadir falla, el panel vuelve abierto a su hueco con su tipo.
- C1029: ni la alumna ni el proyector ven el «+», el panel ni el editor.
"""

import random

from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import TestCase, override_settings
from django.urls import reverse
from wagtail.models import Site

from musica.models import FORMATO_DE_TEXTO, DictadoPage, LibroPage, MusicLibraryIndexPage
from musica.services import audicion, texto_de_ficha

User = get_user_model()

MALICIOSO = (
    "<h2>La mano</h2><script>alert(1)</script>"
    '<p onclick="robar()" style="color:red">Rasguea <strong>abajo</strong> y <em>arriba</em>. '
    '<a href="javascript:alert(2)">trampa</a> '
    '<a href="https://example.com/lick" target="_blank" rel="noopener">el lick</a></p>'
    '<img src="x" onerror="alert(3)"><h4>Cuatro</h4>'
    "<ul><li><p>uno</p></li><li><p>dos</p></li></ul><ol><li><p>primero</p></li></ol><h3>Después</h3>"
)


@override_settings(ALLOWED_HOSTS=["*"])
class TextoEInsertarTest(TestCase):
    def setUp(self):
        self.sitio = Site.objects.get(is_default_site=True)
        biblioteca = MusicLibraryIndexPage(title="Biblioteca", slug="biblio-143")
        self.sitio.root_page.add_child(instance=biblioteca)
        biblioteca.save_revision().publish()
        self.libro = LibroPage(title="Ukelele por progresiones", slug="ukelele-143")
        biblioteca.add_child(instance=self.libro)
        self.libro.save_revision().publish()
        self.profe = User.objects.create_superuser(email="profe-143@example.com", password="x123456789")
        self.alumna = User.objects.create_user(email="alumna-143@example.com", password="x123456789")

    def _ficha(self, bloques=()):
        ficha = DictadoPage(title="1 · Un acorde: Do", slug=f"ficha-{random.randint(0, 10**9)}")
        self.libro.add_child(instance=ficha)
        for tipo, valor in bloques:
            audicion.anadir(ficha, tipo, valor)
        ficha.save_revision().publish()
        return DictadoPage.objects.get(pk=ficha.pk)

    def _rasgueo(self, progresion="I"):
        from musica.services import patrones

        return patrones.valor_de_patron({"progresion": progresion, "tonalidad": "C"}, tipo=patrones.RASGUEO)

    def _dos_rasgueos(self):
        ficha = self._ficha([("patron_rasgueo", self._rasgueo("I")), ("patron_rasgueo", self._rasgueo("I IV"))])
        a, b = ficha.content[0], ficha.content[1]
        return ficha, a.id, b.id

    def _recargar(self, ficha):
        return DictadoPage.objects.get(pk=ficha.pk)

    def _html(self, ficha, user):
        self.client.force_login(user)
        r = self.client.get(ficha.url, follow=True, HTTP_HOST=self.sitio.hostname)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    # --- C1022 ---

    def test_solo_llega_a_la_base_el_formato_de_las_siete_opciones(self):
        ficha = self._ficha([("patron_rasgueo", self._rasgueo())])
        self.client.force_login(self.profe)
        r = self.client.post(reverse("musica:anadir_texto", args=[ficha.pk]), {"texto": MALICIOSO})
        self.assertEqual(r.status_code, 302)
        guardado = self._recargar(ficha).content[1].value["texto"].source

        for queda in (
            "<h2>La mano</h2>",
            "<h3>Después</h3>",
            "<strong>abajo</strong>",
            "<em>arriba</em>",
            '<a href="https://example.com/lick">el lick</a>',
            # Las listas, sin el <p> que mete Tiptap en cada punto (Draftail lo espera así).
            "<ul><li>uno</li><li>dos</li></ul>",
            "<ol><li>primero</li></ol>",
        ):
            self.assertIn(queda, guardado)
        for fuera in ("<script", "onclick", "style=", "<img", "onerror", "<h4", "javascript:", "target=", "rel="):
            self.assertNotIn(fuera, guardado)

    def test_un_texto_que_solo_es_formato_esta_vacio(self):
        ficha = self._ficha([("patron_rasgueo", self._rasgueo())])
        self.client.force_login(self.profe)
        for vacio in ("<p></p>", "<h2> </h2><p><br></p>", "<ul><li><p></p></li></ul>"):
            r = self.client.post(reverse("musica:anadir_texto", args=[ficha.pk]), {"texto": vacio}, HTTP_HX_REQUEST="true")
            self.assertIn("El texto está vacío.", r.content.decode(), vacio)
        r = self.client.post(
            reverse("musica:anadir_texto", args=[ficha.pk]),
            {"texto": "<p>" + "a" * (texto_de_ficha.TAMANO_MAXIMO + 1) + "</p>"},
            HTTP_HX_REQUEST="true",
        )
        self.assertIn("demasiado largo", r.content.decode())
        self.assertEqual(len(self._recargar(ficha).content), 1)

    def test_lo_escapado_sigue_escapado_al_pintarlo(self):
        ficha = self._ficha([("patron_rasgueo", self._rasgueo())])
        self.client.force_login(self.profe)
        self.client.post(
            reverse("musica:anadir_texto", args=[ficha.pk]), {"texto": "<p>&lt;img src=x onerror=alert(9)&gt;</p>"}
        )
        html = self._html(ficha, self.alumna)
        self.assertIn("&lt;img src=x onerror=alert(9)&gt;", html)
        self.assertNotIn("<img src=x onerror=alert(9)>", html)

    # --- C1023 ---

    def test_el_admin_lee_lo_que_escribe_la_ficha(self):
        from wagtail.admin.rich_text.converters.contentstate import ContentstateConverter

        bloque = DictadoPage._meta.get_field("content").stream_block.child_blocks["texto"].child_blocks["texto"]
        self.assertEqual(type(bloque).__name__, "RichTextBlock")
        self.assertEqual(list(bloque.features), list(FORMATO_DE_TEXTO))

        ficha = self._ficha([("patron_rasgueo", self._rasgueo())])
        self.client.force_login(self.profe)
        self.client.post(reverse("musica:anadir_texto", args=[ficha.pk]), {"texto": MALICIOSO})
        guardado = self._recargar(ficha).content[1].value["texto"].source

        import json

        estado = json.loads(ContentstateConverter(features=list(FORMATO_DE_TEXTO)).from_database_format(guardado))
        tipos = [b["type"] for b in estado["blocks"]]
        for tipo in ("header-two", "header-three", "unordered-list-item", "ordered-list-item"):
            self.assertIn(tipo, tipos)
        estilos = {r["style"] for b in estado["blocks"] for r in b["inlineStyleRanges"]}
        self.assertEqual(estilos, {"BOLD", "ITALIC"})
        self.assertIn("LINK", {e["type"] for e in estado["entityMap"].values()})
        # Los puntos de la lista son uno por <li>, con su texto.
        self.assertEqual(
            [b["text"] for b in estado["blocks"] if b["type"] == "unordered-list-item"], ["uno", "dos"]
        )

        r = self.client.get(reverse("wagtailadmin_pages:edit", args=[ficha.pk]))
        self.assertEqual(r.status_code, 200)

    # --- C1024 ---

    def test_un_texto_llano_de_la_fase_142_no_pierde_nada(self):
        llano = "Primero la mano.\nSin prisa.\n\nVer https://example.com/lick & <b>esto</b>"
        ficha = self._ficha([("texto", {"texto": llano})])
        html = self._html(ficha, self.profe)
        self.assertIn("<p>Primero la mano.<br>Sin prisa.</p>", html)
        self.assertIn('href="https://example.com/lick"', html)
        # Lo que parecía una etiqueta en un texto llano era texto.
        self.assertIn("&lt;b&gt;esto&lt;/b&gt;", html)
        # Y en el editor entra en párrafos (escapado dentro del <textarea>).
        para_editor = texto_de_ficha.para_editor(self._recargar(ficha).content[0].value["texto"])
        self.assertTrue(para_editor.startswith("<p>Primero la mano.<br>Sin prisa.</p>"))
        self.assertIn("&lt;p&gt;Primero la mano.", html)

    # --- C1026 y Anti-A ---

    def test_el_mas_mete_cada_bloque_en_su_hueco_sin_tocar_los_demas(self):
        ficha, a, b = self._dos_rasgueos()
        antes = {x.id: dict(x.value) for x in ficha.content}
        self.client.force_login(self.profe)
        url = reverse("musica:anadir_texto", args=[ficha.pk])

        self.client.post(url, {"texto": "Al principio", "despues_de": audicion.AL_PRINCIPIO})
        self.client.post(url, {"texto": "Entre los dos", "despues_de": a})
        self.client.post(url, {"texto": "Al final, sin hueco"})
        self.client.post(
            reverse("musica:anadir_rasgueo", args=[ficha.pk]),
            {"progresion": "I V", "tonalidad": "C", "despues_de": b},
        )
        self.client.post(
            reverse("musica:anadir_audiometrico", args=[ficha.pk]),
            {"distancia": audicion.DISTANCIAS[0][0], "cuantos": 2, "despues_de": a},
        )
        ficha = self._recargar(ficha)
        orden = [x.id if x.id in (a, b) else x.block_type for x in ficha.content]
        self.assertEqual(
            orden,
            ["texto", a, "audiometrico", "audiometrico", "texto", b, "patron_rasgueo", "texto"],
        )
        textos = [x.value["texto"].source for x in ficha.content if x.block_type == "texto"]
        self.assertEqual(textos, ["<p>Al principio</p>", "<p>Entre los dos</p>", "<p>Al final, sin hueco</p>"])
        # Los dos de antes, con su id y su valor de siempre.
        despues = {x.id: dict(x.value) for x in ficha.content if x.id in (a, b)}
        self.assertEqual(despues, antes)
        # Y los ejercicios se numeran por orden, sin contar los textos.
        self.assertEqual([n for _, n in ficha.ejercicios() if n], [1, 2, 3, 4, 5])

    def test_un_hueco_que_ya_no_esta_da_404_y_no_toca_nada(self):
        ficha, a, _ = self._dos_rasgueos()
        self.client.force_login(self.profe)
        r = self.client.post(
            reverse("musica:anadir_texto", args=[ficha.pk]), {"texto": "x", "despues_de": "no-existe"}
        )
        self.assertEqual(r.status_code, 404)
        self.assertEqual(len(self._recargar(ficha).content), 2)

    # --- C1027 ---

    def test_un_solo_panel_con_los_ocho_formularios_y_un_hueco_por_sitio(self):
        ficha, a, b = self._dos_rasgueos()
        html = self._html(ficha, self.profe)
        self.assertEqual(html.count('class="fa-insertar"'), 1)
        for tipo in ("texto", "imagen", "partitura", "patron_rasgueo", "patron_piano", "dictado_abc", "dictado_imagen", "audiometrico"):
            self.assertEqual(html.count(f'<form class="fa-anadir" data-tipo="{tipo}"'), 1, tipo)
            self.assertEqual(html.count(f'type="radio" name="fa-tipo-{ficha.pk}" value="{tipo}"'), 1, tipo)
        self.assertEqual(html.count('class="fa-hueco"'), 3)
        for hueco in (audicion.AL_PRINCIPIO, a, b):
            self.assertIn(f'data-despues-de="{hueco}"', html)
        # Cerrado, tras el último bloque, y sus formularios apuntan ahí.
        self.assertIn(f'id="fa-insertar-{ficha.pk}" hidden', html)
        self.assertEqual(html.count(f'name="despues_de" value="{b}"'), 8)
        self.assertLess(html.index(f'data-despues-de="{b}"'), html.index('class="fa-insertar"'))
        self.assertNotIn('class="fa-editor"', html)

    def test_en_una_ficha_vacia_el_panel_ya_esta_abierto(self):
        ficha = self._ficha()
        html = self._html(ficha, self.profe)
        self.assertEqual(html.count('class="fa-hueco"'), 1)
        self.assertNotIn(f'id="fa-insertar-{ficha.pk}" hidden', html)
        self.assertEqual(html.count(f'name="despues_de" value="{audicion.AL_PRINCIPIO}"'), 8)

    # --- C1028 ---

    def test_si_falla_el_panel_vuelve_abierto_a_su_hueco_con_su_tipo(self):
        ficha, a, b = self._dos_rasgueos()
        self.client.force_login(self.profe)
        r = self.client.post(
            reverse("musica:anadir_rasgueo", args=[ficha.pk]),
            {"progresion": "I V7", "tonalidad": "C", "despues_de": a},
            HTTP_HX_REQUEST="true",
        )
        html = r.content.decode()
        self.assertIn("No entiendo «V7»", html)
        self.assertNotIn(f'id="fa-insertar-{ficha.pk}" hidden', html)
        self.assertLess(html.index(f'data-despues-de="{a}"'), html.index('class="fa-insertar"'))
        self.assertLess(html.index('class="fa-insertar"'), html.index(f'data-despues-de="{b}"'))
        self.assertIn(f'name="fa-tipo-{ficha.pk}" value="patron_rasgueo" checked', html)
        self.assertEqual(html.count(f'name="despues_de" value="{a}"'), 8)
        # Lo escrito vuelve en su campo.
        self.assertIn('value="I V7"', html)

        r = self.client.post(
            reverse("musica:anadir_texto", args=[ficha.pk]),
            {"texto": "<p></p>", "despues_de": audicion.AL_PRINCIPIO},
            HTTP_HX_REQUEST="true",
        )
        html = r.content.decode()
        self.assertIn("El texto está vacío.", html)
        self.assertLess(html.index('class="fa-insertar"'), html.index(f'data-despues-de="{a}"'))
        self.assertIn(f'name="fa-tipo-{ficha.pk}" value="texto" checked', html)
        self.assertEqual(len(self._recargar(ficha).content), 2)

    # --- C1029 ---

    def test_ni_la_alumna_ni_el_proyector_ven_el_mas_ni_el_editor(self):
        ficha = self._ficha([("texto", {"texto": "<p>Hola</p>"}), ("patron_rasgueo", self._rasgueo())])
        html = self._html(ficha, self.profe)
        for esta in ('class="fa-hueco"', 'class="fa-insertar"', "data-editor-texto", "js/editor_texto.js"):
            self.assertIn(esta, html)

        self.client.logout()
        html = self._html(ficha, self.alumna)
        self.assertIn("<p>Hola</p>", html)
        for no in ('class="fa-hueco"', 'class="fa-insertar"', "data-editor-texto", "js/editor_texto.js", "＋ Texto"):
            self.assertNotIn(no, html)

        html = render_to_string(
            "musica/partials/ficha.html", {"ficha": ficha, "modo": "clase", "puede_editar": True}
        )
        for no in ('class="fa-hueco"', 'class="fa-insertar"', "data-editor-texto", "js/editor_texto.js"):
            self.assertNotIn(no, html)
