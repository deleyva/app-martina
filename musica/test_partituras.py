"""Partituras de las fichas (fase 134): riffs, arpegios y acompañamientos nota a nota.

Fija:

- Una partitura es otro ejercicio de la ficha, de ukelele o de piano, escrito
  en alphaTex. Quien escribe pone las notas; la cabecera la pone el servidor.
- Solo la añade y la edita quien puede editar la ficha; lo que no vale no se guarda.
- Se enlaza a una canción como un patrón, y en el artículo sale tal cual, sin transportar.
- Entra en libros y sesiones con su nombre y su icono.
"""

import json
import random
import re
from datetime import date
from html import unescape

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from wagtail.models import Site

from musica.models import DictadoPage, LibroPage, MusicLibraryIndexPage, PartituraBlock, PatronDeCancion, RecursoPage
from musica.services import audicion, partituras
from my_library.libros import material_de

User = get_user_model()

RIFF = {"titulo": "El riff", "instrumento": "ukelele", "tex": ":8 0.3 0.2 0.4 3.1 |", "tempo": 96}
RASGUEO = {"titulo": "", "progresion": "I IV", "patron": "negras", "tonalidad": "C", "tempo": 80}


class ServicioTest(SimpleTestCase):
    def test_una_partitura_nueva_nace_con_el_ejemplo_de_su_instrumento(self):
        uke = partituras.valor_de_partitura({})
        self.assertEqual(uke, {"titulo": "", "instrumento": "ukelele", "tex": partituras.EJEMPLOS["ukelele"], "tempo": 80})
        piano = partituras.valor_de_partitura({"instrumento": "piano", "titulo": " Bajo de Stand by Me "})
        self.assertEqual((piano["titulo"], piano["tex"]), ("Bajo de Stand by Me", partituras.EJEMPLOS["piano"]))

    def test_lo_que_no_vale_no_se_guarda(self):
        with self.assertRaisesMessage(partituras.PartituraNoValida, "solo de ukelele o de piano"):
            partituras.valor_de_partitura({"instrumento": "banjo"})
        with self.assertRaisesMessage(partituras.PartituraNoValida, "vacía"):
            partituras.valor_de_partitura({"tex": "   "}, RIFF)
        with self.assertRaisesMessage(partituras.PartituraNoValida, "8000"):
            partituras.valor_de_partitura({"tex": "0.1 " * 3000}, RIFF)

    def test_editar_conserva_lo_que_el_formulario_no_trae_y_recorta_el_tempo(self):
        valor = partituras.valor_de_partitura({"tex": "0.1.1\r\n|", "tempo": "999"}, RIFF)
        self.assertEqual(valor, {"titulo": "El riff", "instrumento": "ukelele", "tex": "0.1.1\n|", "tempo": 200})
        self.assertEqual(partituras.valor_de_partitura({"tex": "x", "tempo": "zz"}, RIFF)["tempo"], 96)

    def test_la_cabecera_la_pone_el_servidor(self):
        self.assertEqual(
            partituras.tex_completo(RIFF),
            "\\tempo 96 \\instrument 24 \\tuning A4 E4 C4 G4 \\displaytranspose 0\n.\n:8 0.3 0.2 0.4 3.1 |",
        )
        piano = partituras.tex_completo({"instrumento": "piano", "tex": "C4.1", "tempo": 60})
        self.assertEqual(piano, "\\tempo 60 \\instrument piano\n.\nC4.1")
        self.assertNotIn("tuning", piano)

    def test_un_texto_con_su_propia_cabecera_se_respeta(self):
        entero = "\\tempo 120 \\tuning A4 E4 C4 G3 . 0.4.1"
        self.assertEqual(partituras.tex_completo({**RIFF, "tex": entero}), entero)

    def test_una_partitura_guardada_tras_transportarla_manda_su_tempo(self):
        # Fase 135: lo que guarda «Guardar en este tono» lleva la cabecera entera.
        entero = "\\track \"\" {\n instrument acousticguitarnylon\n}\n\\tuning (A4 E4 C4 G4)\n\\displaytranspose 0\n\\tempo 120\n\\ks a\n 0.1.4"
        valor = {**RIFF, "tex": entero, "tempo": 96}
        self.assertEqual(partituras.tex_completo(valor), entero)
        self.assertEqual(partituras.tempo_de(valor), 120)
        self.assertEqual(partituras.para_el_navegador(valor)["tempo"], 120)
        self.assertEqual(partituras.tempo_de(RIFF), 96)
        self.assertEqual(partituras.tempo_de({**RIFF, "tex": "\\tuning A4 E4 C4 G4 . 0.1.4"}), 96)

    def test_lo_que_viaja_al_navegador(self):
        datos = partituras.para_el_navegador(RIFF)
        self.assertEqual((datos["instrumento"], datos["tempo"]), ("ukelele", 96))
        # Cabecera y notas por separado, para transportar: juntas son el texto entero.
        self.assertEqual(datos["cabecera"] + "\n.\n" + datos["cuerpo"], datos["tex"])
        self.assertEqual(datos["cuerpo"], RIFF["tex"])
        propia = partituras.para_el_navegador({**RIFF, "tex": "\\tempo 60 . 0.1.1"})
        self.assertEqual((propia["cabecera"], propia["cuerpo"]), ("", propia["tex"]))
        self.assertTrue(datos["tex"].startswith("\\tempo 96"))
        # Un bloque roto no rompe la página.
        self.assertEqual(partituras.para_el_navegador({})["instrumento"], "ukelele")

    def test_el_bloque_valida_como_el_formulario(self):
        bloque = PartituraBlock()
        limpio = bloque.clean(bloque.to_python(RIFF))
        self.assertEqual(dict(limpio), RIFF)
        with self.assertRaises(ValidationError):
            bloque.clean(bloque.to_python({**RIFF, "tex": "0.1 " * 3000}))


def _datos_de(html, atributo):
    return [json.loads(unescape(m)) for m in re.findall(rf'{atributo}="([^"]*)"', html)]


@override_settings(ALLOWED_HOSTS=["*"])
class PartituraEnLaFichaTest(TestCase):
    def setUp(self):
        self.sitio = Site.objects.get(is_default_site=True)
        self.biblioteca = MusicLibraryIndexPage(title="Biblioteca", slug="biblio-partituras")
        self.sitio.root_page.add_child(instance=self.biblioteca)
        self.biblioteca.save_revision().publish()
        self.libro = LibroPage(title="Ukelele por progresiones", slug="ukelele-partituras")
        self.biblioteca.add_child(instance=self.libro)
        self.libro.save_revision().publish()
        self.profe = User.objects.create_superuser(email="profe-part@example.com", password="x123456789")
        self.alumna = User.objects.create_user(email="alumna-part@example.com", password="x123456789")

    def _ficha(self, *valores, titulo="I – vi"):
        ficha = DictadoPage(title=titulo, slug=f"ficha-{random.randint(0, 10**9)}")
        self.libro.add_child(instance=ficha)
        for tipo, valor in valores:
            audicion.anadir(ficha, tipo, valor)
        ficha.save_revision().publish()
        return DictadoPage.objects.get(pk=ficha.pk)

    def _get(self, pagina, user=None):
        self.client.logout()
        if user:
            self.client.force_login(user)
        r = self.client.get(pagina.url, follow=True, HTTP_HOST=self.sitio.hostname)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_anadir_y_editar_una_partitura(self):
        ficha = self._ficha()
        self.client.force_login(self.profe)
        r = self.client.post(
            reverse("musica:anadir_partitura", args=[ficha.pk]),
            {"instrumento": "piano", "titulo": "El bajo"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(r.status_code, 200)
        (datos,) = _datos_de(r.content.decode(), "data-partitura")
        self.assertEqual(datos["instrumento"], "piano")
        self.assertIn("\\instrument piano", datos["tex"])
        ficha = DictadoPage.objects.get(pk=ficha.pk)
        self.assertEqual([b.block_type for b in ficha.content], ["partitura"])
        bloque_id = ficha.content[0].id
        revisiones = ficha.revisions.count()
        r = self.client.post(
            reverse("musica:editar_partitura", args=[ficha.pk, bloque_id]),
            {"instrumento": "ukelele", "titulo": "El riff", "tex": RIFF["tex"], "tempo": "96"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(r.status_code, 200)
        ficha = DictadoPage.objects.get(pk=ficha.pk)
        self.assertEqual(ficha.revisions.count(), revisiones + 1)
        self.assertEqual(ficha.content[0].id, bloque_id)
        self.assertEqual(dict(ficha.content[0].value), RIFF)
        self.assertFalse(ficha.es_antigua)

    def test_lo_que_no_vale_no_se_guarda_y_se_dice_con_lo_tecleado(self):
        ficha = self._ficha(("partitura", RIFF))
        bloque_id = ficha.content[0].id
        self.client.force_login(self.profe)
        r = self.client.post(
            reverse("musica:editar_partitura", args=[ficha.pk, bloque_id]),
            {"tex": "  ", "titulo": "Otro"},
            HTTP_HX_REQUEST="true",
        )
        self.assertIn("La partitura está vacía.", r.content.decode())
        r = self.client.post(
            reverse("musica:anadir_partitura", args=[ficha.pk]), {"instrumento": "banjo"}, HTTP_HX_REQUEST="true"
        )
        self.assertIn("solo de ukelele o de piano", r.content.decode())
        ficha = DictadoPage.objects.get(pk=ficha.pk)
        self.assertEqual([dict(b.value) for b in ficha.content], [RIFF])

    def test_la_alumna_y_quien_no_ha_entrado_no_tocan_nada_ni_ven_el_editor(self):
        ficha = self._ficha(("partitura", RIFF))
        urls = (
            reverse("musica:anadir_partitura", args=[ficha.pk]),
            reverse("musica:editar_partitura", args=[ficha.pk, ficha.content[0].id]),
        )
        for quien in (self.alumna, None):
            self.client.logout()
            if quien:
                self.client.force_login(quien)
            for url in urls:
                self.assertEqual(self.client.post(url, {"tex": "0.1.1"}).status_code, 403, url)
        self.assertEqual(dict(DictadoPage.objects.get(pk=ficha.pk).content[0].value), RIFF)
        html = self._get(ficha, self.alumna)
        self.assertEqual(len(_datos_de(html, "data-partitura")), 1)
        self.assertIn("vendor/alphatab/alphaTab.min.js", html)
        self.assertNotIn("Editar la partitura", html)
        self.assertNotIn("＋ Partitura", html)
        # Fase 135: transportar es de quien mira; guardar el tono, de quien edita.
        self.assertIn("data-pt-tonalidad", html)
        self.assertNotIn("Guardar en este tono", html)
        self.assertIn("Guardar en este tono", self._get(ficha, self.profe))

    def test_el_editor_de_partituras_no_toca_otros_ejercicios(self):
        ficha = self._ficha(("patron_rasgueo", RASGUEO), ("partitura", RIFF))
        self.client.force_login(self.profe)
        r = self.client.post(reverse("musica:editar_partitura", args=[ficha.pk, ficha.content[0].id]), {"tex": "0.1.1"})
        self.assertEqual(r.status_code, 404)
        r = self.client.post(reverse("musica:editar_rasgueo", args=[ficha.pk, ficha.content[1].id]), {"progresion": "I"})
        self.assertEqual(r.status_code, 404)
        ficha = DictadoPage.objects.get(pk=ficha.pk)
        self.assertEqual([dict(b.value) for b in ficha.content], [RASGUEO, RIFF])

    def test_entra_en_los_libros_con_su_nombre_y_el_indice_rotula_la_ficha(self):
        ficha = self._ficha(("patron_rasgueo", RASGUEO), ("partitura", RIFF), ("partitura", {**RIFF, "titulo": ""}))
        _, riff, sin_titulo = material_de(ficha)
        self.assertEqual(riff.describir(), ("🎸", "I – vi · 2 · El riff", "Partitura de ukelele"))
        self.assertEqual(sin_titulo.title, "I – vi · 3 · Partitura de ukelele")
        self.assertTrue(ficha.es_ficha_de_ukelele)
        self.assertFalse(ficha.es_ficha_de_piano)
        piano = self._ficha(("partitura", {**RIFF, "instrumento": "piano", "tex": "C4.1"}), titulo="Piano")
        self.assertEqual(material_de(piano)[0].describir()[::2], ("🎹", "Partitura de piano"))
        self.assertTrue(piano.es_ficha_de_piano)
        # Mezclada o vacía, sigue siendo «de audición», como antes.
        mezcla = self._ficha(("partitura", RIFF), ("partitura", {**RIFF, "instrumento": "piano"}), titulo="Mezcla")
        self.assertFalse(mezcla.es_ficha_de_ukelele or mezcla.es_ficha_de_piano)
        self.assertFalse(self._ficha(titulo="Vacía").es_ficha_de_ukelele)

    def test_se_enlaza_a_una_cancion_y_alli_sale_tal_cual(self):
        ficha = self._ficha(("partitura", RIFF))
        cancion = RecursoPage(
            title="Send My Love", slug="send-my-love", date=date(2026, 12, 4), intro="x",
            chordpro="{title: X}\n[C]La", key_fifths=3, key_mode="major", tempo_bpm=164,
        )
        self.biblioteca.add_child(instance=cancion)
        cancion.save_revision().publish()
        self.client.force_login(self.profe)
        r = self.client.post(
            reverse("musica:enlazar_cancion", args=[ficha.pk, ficha.content[0].id]),
            {"cancion": cancion.pk, "seccion": "Intro"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(r.status_code, 200)
        self.assertIn("Send My Love", r.content.decode())
        self.assertEqual(PatronDeCancion.objects.get().transporte(), RIFF)
        html = self._get(cancion, self.alumna)
        self.assertIn('id="para-tocarla"', html)
        (datos,) = _datos_de(html, "data-partitura")
        # Ni la armadura ni el tempo de la canción la cambian: es música escrita.
        self.assertEqual(datos, partituras.para_el_navegador(RIFF))
        self.assertNotIn("Editar la partitura", html)
        # Y se ofrece para enlazar desde la canción.
        from musica.templatetags.audicion_tags import patrones_enlazables

        self.assertEqual([r for _, r in patrones_enlazables()], ["🎸 I – vi · 1 · El riff (Partitura de ukelele)"])
