"""Libros por progresiones (fase 132): canciones y patrones enlazados, y el rasgueo.

Fija:

- Un patrón de una ficha se enlaza a una canción desde la ficha o desde el
  artículo, y es el mismo dato. Solo quien puede editar la página desde la que
  enlaza.
- El artículo enseña «Para tocarla» con el patrón en la armadura y el tempo de
  la canción, en el modo del patrón. Sin enlaces, nada.
- Un rasgueo de ukelele es otro ejercicio de la ficha, con los mismos datos que
  el de piano y su propio catálogo; los acordes salen de los grados.
- El estilo es un campo opcional del patrón.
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

from musica.models import (
    DictadoPage,
    EjercicioDeFicha,
    LibroPage,
    MusicLibraryIndexPage,
    PatronDeCancion,
    PatronRasgueoBlock,
    RecursoPage,
)
from musica.services import audicion, patrones
from my_library.libros import material_de

User = get_user_model()

PIANO = {"titulo": "", "progresion": "I IV", "patron": "blancas", "tonalidad": "C", "tempo": 80, "por_linea": 0}
RASGUEO = {"titulo": "", "progresion": "I IV", "patron": "negras", "tonalidad": "C", "tempo": 80}


class AcordesTest(SimpleTestCase):
    """C966: los acordes salen de los grados y la tonalidad, bien escritos."""

    def test_los_nombres_de_siempre(self):
        self.assertEqual(patrones.acordes_de([1, 6, 4, 5], "C"), ["C", "Am", "F", "G"])
        self.assertEqual(patrones.acordes_de([1, 5, 4], "Bm"), ["Bm", "F#m", "Em"])
        self.assertEqual(patrones.acordes_de([4], "F"), ["Bb"])
        self.assertEqual(patrones.acordes_de([7], "C"), ["Bdim"])
        self.assertEqual(patrones.acordes_de([1, 7, 6], "Am"), ["Am", "G", "F"])
        self.assertEqual(patrones.acordes_de([1, 4, 5], "F#"), ["F#", "B", "C#"])
        self.assertEqual(patrones.acordes_de([1], "no-existe"), [])

    def test_en_las_24_tonalidades_cada_acorde_cae_en_su_nota_y_con_su_letra(self):
        natural = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
        cat = patrones.catalogo()
        self.assertEqual(len(cat["tonalidades"]), 24)
        for t in cat["tonalidades"]:
            escala = cat["modos"][t["modo"]]["escala"]
            tonica = natural[t["letra"]] + t["alt"]
            nombres = patrones.acordes_de([1, 2, 3, 4, 5, 6, 7], t["id"])
            # Siete letras distintas, una por grado y en orden.
            letras = [n[0] for n in nombres]
            self.assertEqual(len(set(letras)), 7, t["id"])
            inicio = "CDEFGAB".index(t["letra"])
            self.assertEqual(letras, [("CDEFGAB" * 2)[inicio + i] for i in range(7)], t["id"])
            for i, nombre in enumerate(nombres):
                m = re.match(r"^([A-G])(#*|b*)(m|dim)?$", nombre)
                self.assertTrue(m, nombre)
                nota = (natural[m.group(1)] + m.group(2).count("#") - m.group(2).count("b")) % 12
                self.assertEqual(nota, (tonica + escala[i]) % 12, f"{t['id']} grado {i + 1}: {nombre}")
                # Como mucho una alteración: nada de dobles sostenidos en el cifrado.
                self.assertLessEqual(len(m.group(2)), 1, nombre)

    def test_la_armadura_de_la_cancion_en_el_modo_del_patron(self):
        self.assertEqual(patrones.tonalidad_de_armadura(2, "menor"), "Bm")
        self.assertEqual(patrones.tonalidad_de_armadura(2, "mayor"), "D")
        self.assertEqual(patrones.tonalidad_de_armadura(-3, "mayor"), "Eb")
        self.assertEqual(patrones.tonalidad_de_armadura(None, "mayor"), "")
        self.assertEqual(patrones.tonalidad_de_armadura(9, "mayor"), "")
        # Todas las armaduras dan una tonalidad del catálogo.
        ids = {i for i, _ in patrones.tonalidades()}
        for modo in ("mayor", "menor"):
            for q in range(-6, 7):
                self.assertIn(patrones.tonalidad_de_armadura(q, modo), ids, (q, modo))

    def test_llevar_un_patron_a_una_cancion_cambia_dos_datos(self):
        self.assertEqual(
            patrones.en_la_cancion(PIANO, 3, 104),
            {**PIANO, "tonalidad": "A", "tempo": 104},
        )
        # Una progresión mayor en una canción anotada en menor: su relativo mayor.
        self.assertEqual(patrones.en_la_cancion(PIANO, 0, None)["tonalidad"], "C")
        menor = {**PIANO, "progresion": "i v iv", "tonalidad": "Am"}
        self.assertEqual(patrones.en_la_cancion(menor, 2, 103)["tonalidad"], "Bm")
        # Lo que la canción no dice se queda como en la ficha, y el original no se toca.
        self.assertEqual(patrones.en_la_cancion(PIANO, None, None), PIANO)
        self.assertEqual(PIANO["tonalidad"], "C")
        # Un tempo fuera de lo que se puede tocar se recorta.
        self.assertEqual(patrones.en_la_cancion(PIANO, 0, 260)["tempo"], 200)


class RasgueoTest(SimpleTestCase):
    """C965 y C969: el catálogo, el bloque y el estilo."""

    def test_el_catalogo_de_rasgueos_es_otro_y_tiene_su_orden(self):
        ids = [i for i, _ in patrones.patrones(patrones.RASGUEO)]
        self.assertEqual(ids[:5], ["negras", "negra-dos-corcheas", "corcheas-acento", "contratiempo", "isleno"])
        self.assertEqual(len(set(ids)), len(ids))
        # Cada catálogo va por su tipo: «negras» está en los dos y no es el mismo patrón.
        self.assertEqual(patrones.nombre_del_patron("negras", patrones.RASGUEO), "Cuatro negras hacia abajo")
        self.assertNotEqual(patrones.nombre_del_patron("negras"), "Cuatro negras hacia abajo")
        self.assertEqual(patrones.nombre_del_patron("isleno"), "")

    def test_el_estilo_es_opcional(self):
        self.assertEqual(patrones.estilo_del_patron("contratiempo", patrones.RASGUEO), "reggae")
        self.assertEqual(patrones.estilo_del_patron("negra-dos-corcheas", patrones.RASGUEO), "")
        self.assertEqual(patrones.estilo_del_patron("blancas"), "")
        self.assertEqual(patrones.estilo_del_patron("no-existe", patrones.RASGUEO), "")

    def test_el_valor_de_un_rasgueo_no_lleva_compases_por_linea(self):
        valor = patrones.valor_de_patron({"progresion": "1 4 1 5", "patron": "isleno", "tonalidad": "G"}, tipo=patrones.RASGUEO)
        self.assertEqual(valor, {"titulo": "", "progresion": "I IV I V", "patron": "isleno", "tonalidad": "G", "tempo": 80})
        # El de piano sigue llevándolos (Anti-A).
        self.assertIn("por_linea", patrones.valor_de_patron({"progresion": "I V"}))

    def test_un_patron_de_piano_no_vale_como_rasgueo_ni_al_reves(self):
        with self.assertRaises(patrones.PatronNoValido):
            patrones.valor_de_patron({"progresion": "I IV", "patron": "alberti"}, tipo=patrones.RASGUEO)
        with self.assertRaises(patrones.PatronNoValido):
            patrones.valor_de_patron({"progresion": "I IV", "patron": "isleno"})

    def test_el_bloque_valida_como_el_de_piano(self):
        bloque = PatronRasgueoBlock()
        limpio = bloque.clean(bloque.to_python({**RASGUEO, "progresion": "I V IV I", "tonalidad": "Am"}))
        self.assertEqual((limpio["progresion"], limpio["tonalidad"]), ("i v iv i", "Am"))
        with self.assertRaises(ValidationError):
            bloque.clean(bloque.to_python({**RASGUEO, "progresion": "I V7"}))
        with self.assertRaises(ValidationError):
            bloque.clean(bloque.to_python({**RASGUEO, "patron": "alberti"}))

    def test_lo_que_viaja_al_navegador(self):
        datos = patrones.rasgueo_para_el_navegador({**RASGUEO, "progresion": "I vi IV V", "patron": "contratiempo", "tempo": 96})
        self.assertEqual(datos["grados"], ["I", "vi", "IV", "V"])
        self.assertEqual(datos["gu"], "x . v . x . v .")
        self.assertEqual((datos["compas"], datos["tonalidad"], datos["tempo"]), ("4/4", "C", 96))
        # Las doce mayores, cada una con sus cuatro acordes.
        self.assertEqual(len(datos["acordes"]), 12)
        self.assertEqual(datos["acordes"]["C"], ["C", "Am", "F", "G"])
        self.assertEqual(datos["acordes"]["F"], ["F", "Dm", "Bb", "C"])
        menor = patrones.rasgueo_para_el_navegador({**RASGUEO, "progresion": "i v iv", "tonalidad": "Am"})
        self.assertEqual(menor["acordes"]["Bm"], ["Bm", "F#m", "Em"])
        self.assertNotIn("C", menor["acordes"])
        # Un bloque roto no rompe la página.
        self.assertEqual(patrones.rasgueo_para_el_navegador({"progresion": "zz"})["grados"], [])


def _datos_de(html, atributo):
    """Los JSON de todos los `atributo="…"` de una página."""
    return [json.loads(unescape(m)) for m in re.findall(rf'{atributo}="([^"]*)"', html)]


@override_settings(ALLOWED_HOSTS=["*"])
class EnlacesTest(TestCase):
    def setUp(self):
        self.sitio = Site.objects.get(is_default_site=True)
        self.biblioteca = MusicLibraryIndexPage(title="Biblioteca", slug="biblio-progresiones")
        self.sitio.root_page.add_child(instance=self.biblioteca)
        self.biblioteca.save_revision().publish()
        self.libro = LibroPage(title="Ukelele por progresiones", slug="ukelele-progresiones")
        self.biblioteca.add_child(instance=self.libro)
        self.libro.save_revision().publish()
        self.profe = User.objects.create_superuser(email="profe-prog@example.com", password="x123456789")
        self.alumna = User.objects.create_user(email="alumna-prog@example.com", password="x123456789")

    def _ficha(self, *valores, titulo="Un acorde"):
        ficha = DictadoPage(title=titulo, slug=f"ficha-{random.randint(0, 10**9)}")
        self.libro.add_child(instance=ficha)
        for tipo, valor in valores:
            audicion.anadir(ficha, tipo, valor)
        ficha.save_revision().publish()
        return DictadoPage.objects.get(pk=ficha.pk)

    def _cancion(self, titulo="We Will Rock You", **campos):
        cancion = RecursoPage(
            title=titulo,
            slug=f"cancion-{random.randint(0, 10**9)}",
            date=date(2026, 12, 4),
            intro="Una canción",
            chordpro="{title: X}\n[C]La la",
            **campos,
        )
        self.biblioteca.add_child(instance=cancion)
        cancion.save_revision().publish()
        return RecursoPage.objects.get(pk=cancion.pk)

    def _get(self, pagina, user=None):
        self.client.logout()
        if user:
            self.client.force_login(user)
        r = self.client.get(pagina.url, follow=True, HTTP_HOST=self.sitio.hostname)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def _enlazar(self, ficha, bloque_id, cancion, **datos):
        return self.client.post(
            reverse("musica:enlazar_cancion", args=[ficha.pk, bloque_id]),
            {"cancion": cancion.pk, **datos},
            HTTP_HX_REQUEST="true",
        )

    # --- C960: desde la ficha ---

    def test_enlazar_desde_la_ficha_lo_ensena_debajo_del_patron(self):
        ficha = self._ficha(("patron_piano", PIANO))
        bloque_id = ficha.content[0].id
        cancion = self._cancion()
        revisiones = ficha.revisions.count()
        self.client.force_login(self.profe)
        r = self._enlazar(ficha, bloque_id, cancion, seccion="Estribillo", es_meta="1")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn("fa-canciones", html)
        self.assertIn("We Will Rock You", html)
        self.assertIn("· Estribillo", html)
        self.assertIn("fa-meta", html)
        self.assertIn(f"{cancion.url}#para-tocarla", html)
        enlace = PatronDeCancion.objects.get()
        self.assertEqual((enlace.cancion_id, enlace.ejercicio.ficha_id, enlace.ejercicio.bloque_id), (cancion.pk, ficha.pk, bloque_id))
        self.assertEqual((enlace.seccion, enlace.es_meta), ("Estribillo", True))
        # Un enlace no es contenido de la ficha: no deja revisión.
        self.assertEqual(DictadoPage.objects.get(pk=ficha.pk).revisions.count(), revisiones)

    def test_enlazar_dos_veces_no_duplica_y_pone_al_dia(self):
        ficha = self._ficha(("patron_piano", PIANO))
        cancion = self._cancion()
        self.client.force_login(self.profe)
        self._enlazar(ficha, ficha.content[0].id, cancion, seccion="Estrofa")
        self._enlazar(ficha, ficha.content[0].id, cancion, seccion="Estribillo")
        self.assertEqual(list(PatronDeCancion.objects.values_list("seccion", flat=True)), ["Estribillo"])

    # --- Fase 153: la canción, encima del patrón ---

    def _enlazado(self, **datos):
        ficha = self._ficha(("patron_rasgueo", RASGUEO))
        cancion = self._cancion()
        self.client.force_login(self.profe)
        self._enlazar(ficha, ficha.content[0].id, cancion, **datos)
        return ficha, cancion, PatronDeCancion.objects.get()

    def _visor(self, cancion, enlace_pk=None, user=None):
        from musica.enlaces import url_de_la_cancion

        self.client.logout()
        self.client.force_login(user or self.profe)
        url = url_de_la_cancion(PatronDeCancion(cancion=cancion, pk=0)).split("?")[0]
        r = self.client.get(url + (f"?enlace={enlace_pk}" if enlace_pk else ""))
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_ver_la_cancion_sale_en_la_tarjeta_tambien_en_clase(self):
        from django.template.loader import render_to_string

        ficha, cancion, enlace = self._enlazado(seccion="Estribillo")
        for modo in ("pagina", "clase"):
            html = render_to_string(
                "musica/partials/ficha.html",
                {"ficha": ficha, "solo": ficha.content[0].id, "modo": modo, "puede_editar": False},
            )
            self.assertRegex(html, rf'data-ver-cancion="/[^"]*\?enlace={enlace.pk}"', modo)
            # El enlace al artículo sigue.
            self.assertIn(f"{cancion.url}#para-tocarla", html, modo)

    def test_el_visor_abierto_desde_el_patron_trae_el_punto_y_sin_enlace_nada(self):
        ficha, cancion, enlace = self._enlazado(seccion="Estribillo")
        PatronDeCancion.objects.filter(pk=enlace.pk).update(video_desde=75, parrafo=3)
        html = self._visor(cancion, enlace.pk)
        (capa,) = _datos_de(html, "data-capa")
        self.assertEqual((capa["desde"], capa["parrafo"], capa["seccion"]), (75, 3, "Estribillo"))
        self.assertEqual(capa["guardar"], reverse("musica:guardar_punto", args=[enlace.pk]))
        self.assertIn('<button type="button" data-accion="punto"', html)
        # Dentro de la capa no hay barra de volver, y Escape avisa a la página de fuera.
        self.assertIn("capa-cancion:cerrar", html)
        # Anti-A: abierto como siempre, ni dato ni botón.
        normal = self._visor(cancion)
        self.assertEqual(_datos_de(normal, "data-capa"), [])
        self.assertNotIn('<button type="button" data-accion="punto"', normal)
        self.assertNotIn("capa-cancion:cerrar", normal)

    def test_el_punto_de_un_enlace_no_vale_para_otra_cancion(self):
        _, _, enlace = self._enlazado()
        otra = self._cancion("Otra")
        html = self._visor(otra, enlace.pk)
        self.assertEqual(_datos_de(html, "data-capa"), [])
        self.assertEqual(_datos_de(self._visor(otra, "zz"), "data-capa"), [])

    def test_guardar_el_punto_es_de_quien_edita_la_ficha(self):
        ficha, cancion, enlace = self._enlazado()
        url = reverse("musica:guardar_punto", args=[enlace.pk])
        r = self.client.post(url, {"desde": "75.8", "parrafo": "3"})
        self.assertEqual((r.status_code, r.json()), (200, {"desde": 75, "parrafo": 3}))
        enlace.refresh_from_db()
        self.assertEqual((enlace.video_desde, enlace.parrafo), (75, 3))
        # Lo que no es un punto no se guarda.
        for malo in ({"desde": "-1", "parrafo": "0"}, {"desde": "ya", "parrafo": "0"}, {"desde": "1", "parrafo": "99999"}):
            self.assertEqual(self.client.post(url, malo).status_code, 400)
        self.assertEqual(self.client.get(url).status_code, 405)
        # Una alumna y quien no ha entrado: 403 o a iniciar sesión, y nada cambia.
        self.client.force_login(self.alumna)
        self.assertEqual(self.client.post(url, {"desde": "1", "parrafo": "1"}).status_code, 403)
        self.client.logout()
        self.assertIn(self.client.post(url, {"desde": "1", "parrafo": "1"}).status_code, (302, 403))
        enlace.refresh_from_db()
        self.assertEqual((enlace.video_desde, enlace.parrafo), (75, 3))
        # La alumna ve el punto, pero no dónde guardarlo.
        (capa,) = _datos_de(self._visor(cancion, enlace.pk, self.alumna), "data-capa")
        self.assertEqual(capa["desde"], 75)
        self.assertNotIn("guardar", capa)
        # Vacío, se quita el punto.
        self.client.force_login(self.profe)
        self.assertEqual(self.client.post(url, {}).json(), {"desde": None, "parrafo": None})

    def test_volver_a_enlazar_no_borra_el_punto(self):
        ficha, cancion, enlace = self._enlazado()
        PatronDeCancion.objects.filter(pk=enlace.pk).update(video_desde=40, parrafo=2)
        self._enlazar(ficha, ficha.content[0].id, cancion, seccion="Estribillo")
        enlace.refresh_from_db()
        self.assertEqual((enlace.seccion, enlace.video_desde, enlace.parrafo), ("Estribillo", 40, 2))

    def test_la_cancion_de_meta_de_una_ficha_es_una_sola(self):
        ficha = self._ficha(("patron_piano", PIANO), ("patron_rasgueo", RASGUEO))
        a, b = self._cancion("A"), self._cancion("B")
        uno, dos = ficha.content[0].id, ficha.content[1].id
        self.client.force_login(self.profe)
        self._enlazar(ficha, uno, a)
        self._enlazar(ficha, dos, a, es_meta="1")
        # «De meta» es de la canción en el capítulo: lo llevan sus dos enlaces.
        self.assertEqual(set(PatronDeCancion.objects.filter(cancion=a).values_list("es_meta", flat=True)), {True})
        self._enlazar(ficha, uno, b, es_meta="1")
        self.assertEqual(set(PatronDeCancion.objects.filter(cancion=a).values_list("es_meta", flat=True)), {False})
        self.assertEqual(list(PatronDeCancion.objects.filter(cancion=b).values_list("es_meta", flat=True)), [True])
        # La de otra ficha no se toca.
        otra = self._ficha(("patron_piano", PIANO), titulo="Otra")
        self._enlazar(otra, otra.content[0].id, a, es_meta="1")
        self.assertTrue(PatronDeCancion.objects.get(cancion=b).es_meta)

    def test_solo_se_enlaza_a_un_patron(self):
        ficha = self._ficha(("dictado_abc", {"titulo": "", "tipo": "ritmico", "abc": "X:1\nK:C\nc4|", "tempo": 60}))
        cancion = self._cancion()
        self.client.force_login(self.profe)
        self.assertEqual(self._enlazar(ficha, ficha.content[0].id, cancion).status_code, 404)
        self.assertEqual(self._enlazar(ficha, "no-existe", cancion).status_code, 404)
        con_patron = self._ficha(("patron_piano", PIANO), titulo="Con patrón")
        r = self.client.post(reverse("musica:enlazar_cancion", args=[con_patron.pk, con_patron.content[0].id]), {"cancion": "999999"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(PatronDeCancion.objects.count(), 0)

    def test_la_alumna_y_quien_no_ha_entrado_no_enlazan_ni_quitan(self):
        ficha = self._ficha(("patron_piano", PIANO))
        cancion = self._cancion()
        self.client.force_login(self.profe)
        self._enlazar(ficha, ficha.content[0].id, cancion)
        enlace = PatronDeCancion.objects.get()
        ejercicio = enlace.ejercicio
        otra = self._cancion("Otra")
        intentos = (
            (reverse("musica:enlazar_cancion", args=[ficha.pk, ficha.content[0].id]), {"cancion": otra.pk}),
            (reverse("musica:enlazar_patron", args=[otra.pk]), {"ejercicio": ejercicio.pk}),
            (reverse("musica:quitar_enlace", args=[enlace.pk]), {}),
            (reverse("musica:quitar_enlace", args=[enlace.pk]), {"desde": "cancion"}),
        )
        for quien in (self.alumna, None):
            self.client.logout()
            if quien:
                self.client.force_login(quien)
            for url, datos in intentos:
                self.assertEqual(self.client.post(url, datos).status_code, 403, (quien, url))
        self.assertEqual(list(PatronDeCancion.objects.values_list("pk", flat=True)), [enlace.pk])
        # Ni ven el formulario para enlazar.
        self.assertNotIn("Enlazar una canción", self._get(ficha, self.alumna))
        self.assertNotIn("Enlazar un patrón", self._get(cancion, self.alumna))

    def test_quitar_desde_la_ficha(self):
        ficha = self._ficha(("patron_piano", PIANO))
        cancion = self._cancion()
        self.client.force_login(self.profe)
        self._enlazar(ficha, ficha.content[0].id, cancion)
        r = self.client.post(reverse("musica:quitar_enlace", args=[PatronDeCancion.objects.get().pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("We Will Rock You</a>", r.content.decode())
        self.assertEqual(PatronDeCancion.objects.count(), 0)

    # --- C961: desde el artículo, y es el mismo dato ---

    def test_enlazar_desde_la_cancion_se_ve_en_la_ficha(self):
        ficha = self._ficha(("patron_rasgueo", RASGUEO))
        cancion = self._cancion()
        ejercicio = ficha.material_por_ejercicio()[0]
        self.client.force_login(self.profe)
        r = self.client.post(reverse("musica:enlazar_patron", args=[cancion.pk]), {"ejercicio": ejercicio.pk, "seccion": "Riff"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.url.endswith("#para-tocarla"))
        self.assertIn("We Will Rock You", self._get(ficha, self.profe))
        self.assertIn("· Riff", self._get(ficha, self.profe))
        # Y se quita desde la canción.
        r = self.client.post(reverse("musica:quitar_enlace", args=[PatronDeCancion.objects.get().pk]), {"desde": "cancion"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(PatronDeCancion.objects.count(), 0)

    def test_desde_la_cancion_solo_se_enlaza_un_patron(self):
        ficha = self._ficha(("dictado_abc", {"titulo": "", "tipo": "ritmico", "abc": "X:1\nK:C\nc4|", "tempo": 60}))
        dictado = ficha.material_por_ejercicio()[0]
        cancion = self._cancion()
        self.client.force_login(self.profe)
        url = reverse("musica:enlazar_patron", args=[cancion.pk])
        self.assertEqual(self.client.post(url, {"ejercicio": dictado.pk}).status_code, 400)
        self.assertEqual(self.client.post(url, {"ejercicio": "x"}).status_code, 400)
        self.assertEqual(PatronDeCancion.objects.count(), 0)

    def test_los_patrones_que_se_ofrecen_en_la_cancion_son_solo_patrones(self):
        from musica.templatetags.audicion_tags import patrones_enlazables

        self._ficha(
            ("dictado_abc", {"titulo": "", "tipo": "ritmico", "abc": "X:1\nK:C\nc4|", "tempo": 60}),
            ("patron_piano", PIANO),
            ("patron_rasgueo", RASGUEO),
        )
        rotulos = [r for _, r in patrones_enlazables()]
        self.assertEqual(len(rotulos), 2)
        self.assertTrue(rotulos[0].startswith("🎹"))
        self.assertIn("Rasgueo de ukelele · Cuatro negras hacia abajo", rotulos[1])

    # --- C962: «Para tocarla», en la tonalidad y el tempo de la canción ---

    def test_para_tocarla_pinta_el_patron_en_la_tonalidad_de_la_cancion(self):
        ficha = self._ficha(("patron_piano", PIANO), ("patron_rasgueo", RASGUEO))
        cancion = self._cancion(key_fifths=3, key_mode="major", tempo_bpm=104)
        self.client.force_login(self.profe)
        for bloque in ficha.content:
            self._enlazar(ficha, bloque.id, cancion, seccion="Estribillo")
        for quien in (self.profe, self.alumna):
            html = self._get(cancion, quien)
            self.assertIn('id="para-tocarla"', html)
            (piano,) = _datos_de(html, "data-patron-piano")
            self.assertEqual((piano["tonalidad"], piano["tempo"], piano["grados"]), ("A", 104, [1, 4]))
            (rasgueo,) = _datos_de(html, "data-patron-rasgueo")
            self.assertEqual((rasgueo["tonalidad"], rasgueo["tempo"]), ("A", 104))
            self.assertEqual(rasgueo["acordes"]["A"], ["A", "D"])
            # El desplegable de quien mira sale en la tonalidad de la canción.
            self.assertEqual(len(re.findall(r'<option value="A" selected>', html)), 2)
            # Dentro de la canción no se repite la lista de canciones del patrón.
            self.assertNotIn('class="fa-canciones-titulo"', html)
            self.assertIn("Estribillo", html)
        # La ficha sigue en Do: lo guardado no se toca.
        (en_la_ficha,) = _datos_de(self._get(ficha, self.profe), "data-patron-piano")
        self.assertEqual((en_la_ficha["tonalidad"], en_la_ficha["tempo"]), ("C", 80))

    def test_sin_tonalidad_en_la_cancion_sale_como_en_la_ficha(self):
        ficha = self._ficha(("patron_piano", PIANO))
        cancion = self._cancion()
        self.client.force_login(self.profe)
        self._enlazar(ficha, ficha.content[0].id, cancion)
        (piano,) = _datos_de(self._get(cancion, self.alumna), "data-patron-piano")
        self.assertEqual((piano["tonalidad"], piano["tempo"]), ("C", 80))

    def test_sin_enlaces_el_articulo_no_ensena_el_apartado(self):
        cancion = self._cancion()
        for quien in (self.alumna, None):
            html = self._get(cancion, quien)
            self.assertNotIn("para-tocarla", html)
            self.assertNotIn("Para tocarla", html)
        # Quien puede editarla ve dónde enlazar el primero.
        self.assertIn("Enlazar un patrón", self._get(cancion, self.profe))

    def test_el_patron_de_un_libro_privado_no_sale_en_la_cancion(self):
        ficha = self._ficha(("patron_piano", PIANO))
        cancion = self._cancion()
        self.client.force_login(self.profe)
        self._enlazar(ficha, ficha.content[0].id, cancion)
        self.libro.is_private = True
        self.libro.owner = self.profe
        self.libro.save()
        self.assertNotIn("data-patron-piano", self._get(cancion, self.alumna))
        self.assertNotIn("data-patron-piano", self._get(cancion, None))
        self.assertIn("data-patron-piano", self._get(cancion, self.profe))

    # --- C963: el ejercicio borrado no rompe el artículo ---

    def test_borrar_el_ejercicio_no_rompe_la_cancion(self):
        ficha = self._ficha(("patron_piano", PIANO))
        cancion = self._cancion()
        self.client.force_login(self.profe)
        self._enlazar(ficha, ficha.content[0].id, cancion)
        r = self.client.post(reverse("musica:borrar_ejercicio", args=[ficha.pk, ficha.content[0].id]), HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 200)
        html = self._get(cancion, self.alumna)
        self.assertNotIn("data-patron-piano", html)
        self.assertNotIn("para-tocarla", html)

    # --- C965 y C968: el rasgueo en la ficha y en los libros ---

    def test_anadir_y_editar_un_rasgueo(self):
        ficha = self._ficha()
        self.client.force_login(self.profe)
        r = self.client.post(
            reverse("musica:anadir_rasgueo", args=[ficha.pk]),
            {"progresion": "1 4 1 5", "patron": "isleno", "tonalidad": "C"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(r.status_code, 200)
        self.assertIn("data-patron-rasgueo=", r.content.decode())
        ficha = DictadoPage.objects.get(pk=ficha.pk)
        self.assertEqual([b.block_type for b in ficha.content], ["patron_rasgueo"])
        self.assertEqual(
            dict(ficha.content[0].value),
            {"titulo": "", "progresion": "I IV I V", "patron": "isleno", "tonalidad": "C", "tempo": 80},
        )
        bloque_id = ficha.content[0].id
        revisiones = ficha.revisions.count()
        r = self.client.post(
            reverse("musica:editar_rasgueo", args=[ficha.pk, bloque_id]),
            {"progresion": "I", "patron": "negras", "tonalidad": "C", "tempo": "81", "titulo": "We Will Rock You"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(r.status_code, 200)
        ficha = DictadoPage.objects.get(pk=ficha.pk)
        self.assertEqual(ficha.revisions.count(), revisiones + 1)
        self.assertEqual(
            dict(ficha.content[0].value),
            {"titulo": "We Will Rock You", "progresion": "I", "patron": "negras", "tonalidad": "C", "tempo": 81},
        )
        self.assertFalse(ficha.es_antigua)
        self.assertFalse(ficha.es_ficha_de_piano)
        self.assertTrue(ficha.es_ficha_de_ukelele)
        # El índice del libro la rotula como lo que es.
        html = self._get(self.libro, self.alumna)  # el profe ve además el botón «＋ Ficha de audición»
        self.assertIn("Ficha de ukelele", html)
        self.assertNotIn("Ficha de audición", html)

    def test_lo_que_no_vale_no_se_guarda_y_el_aviso_va_en_su_formulario(self):
        ficha = self._ficha(("patron_rasgueo", RASGUEO))
        bloque_id = ficha.content[0].id
        self.client.force_login(self.profe)
        r = self.client.post(
            reverse("musica:anadir_rasgueo", args=[ficha.pk]),
            {"progresion": "I V7", "patron": "negras", "tonalidad": "C"},
            HTTP_HX_REQUEST="true",
        )
        html = r.content.decode()
        self.assertEqual(html.count("No entiendo «V7»"), 1)
        # El aviso sale en el formulario del rasgueo, no en el del piano.
        self.assertLess(html.index("＋ Rasgueo de ukelele"), html.index("No entiendo «V7»"))
        r = self.client.post(
            reverse("musica:editar_rasgueo", args=[ficha.pk, bloque_id]),
            {"progresion": "I IV", "patron": "alberti", "tonalidad": "C"},
            HTTP_HX_REQUEST="true",
        )
        self.assertIn("No hay ningún patrón «alberti»", r.content.decode())
        ficha = DictadoPage.objects.get(pk=ficha.pk)
        self.assertEqual(len(ficha.content), 1)
        self.assertEqual(dict(ficha.content[0].value), RASGUEO)

    def test_cada_editor_solo_toca_su_tipo_de_patron(self):
        ficha = self._ficha(("patron_piano", PIANO), ("patron_rasgueo", RASGUEO))
        piano, rasgueo = ficha.content[0].id, ficha.content[1].id
        self.client.force_login(self.profe)
        datos = {"progresion": "I", "tonalidad": "C"}
        self.assertEqual(self.client.post(reverse("musica:editar_rasgueo", args=[ficha.pk, piano]), datos).status_code, 404)
        self.assertEqual(self.client.post(reverse("musica:editar_patron", args=[ficha.pk, rasgueo]), datos).status_code, 404)
        ficha = DictadoPage.objects.get(pk=ficha.pk)
        self.assertEqual([dict(b.value) for b in ficha.content], [PIANO, RASGUEO])

    def test_la_alumna_no_anade_ni_edita_rasgueos(self):
        ficha = self._ficha(("patron_rasgueo", RASGUEO))
        urls = (
            reverse("musica:anadir_rasgueo", args=[ficha.pk]),
            reverse("musica:editar_rasgueo", args=[ficha.pk, ficha.content[0].id]),
        )
        for quien in (self.alumna, None):
            self.client.logout()
            if quien:
                self.client.force_login(quien)
            for url in urls:
                self.assertEqual(self.client.post(url, {"progresion": "I V"}).status_code, 403, url)
        self.assertEqual(dict(DictadoPage.objects.get(pk=ficha.pk).content[0].value), RASGUEO)

    def test_el_rasgueo_entra_en_los_libros_con_su_nombre_y_su_icono(self):
        ficha = self._ficha(("patron_rasgueo", {**RASGUEO, "patron": "contratiempo"}), titulo="I – IV")
        (ejercicio,) = material_de(ficha)
        self.assertIsInstance(ejercicio, EjercicioDeFicha)
        self.assertEqual(ejercicio.describir(), ("🎸", "I – IV · 1 · I – IV", "Rasgueo de ukelele · Contratiempo con apagado"))
        self.assertEqual(ejercicio.tipo_e_icono(), ("Rasgueo de ukelele", "🎸"))
        con_titulo = self._ficha(("patron_rasgueo", {**RASGUEO, "titulo": "Calm Down"}), titulo="Otra")
        self.assertEqual(material_de(con_titulo)[0].title, "Otra · 1 · Calm Down")

    # --- C969: el estilo ---

    def test_el_estilo_sale_como_etiqueta_y_enlaza_a_su_unidad_si_la_hay(self):
        ficha = self._ficha(("patron_rasgueo", {**RASGUEO, "patron": "contratiempo"}), ("patron_rasgueo", {**RASGUEO, "patron": "negra-dos-corcheas"}))
        html = self._get(ficha, self.alumna)
        self.assertEqual(html.count('<span class="fa-estilo">reggae</span>'), 1)
        # Solo el patrón que tiene estilo lleva etiqueta.
        self.assertEqual(html.count('class="fa-estilo"'), 1)
        unidad = self._cancion("El reggae")
        unidad.faceted_tags.add("estilo:reggae", "tipo:unidad")
        unidad.save_revision().publish()
        html = self._get(ficha, self.alumna)
        self.assertIn(f'<a class="fa-estilo" href="{unidad.url}">reggae</a>', html)

    # --- Fase 137: los patrones de la canción en el visor de letra ---

    def _patrones_del_visor(self, cancion, user):
        from django.test import RequestFactory

        from musica.templatetags.letras_tags import patrones_del_visor

        request = RequestFactory().get("/")
        request.user = user
        salida = patrones_del_visor({"request": request}, cancion)
        return json.loads(salida) if salida else []

    def test_el_visor_ofrece_los_patrones_enlazados_y_nada_si_no_hay(self):
        ficha = self._ficha(("patron_piano", PIANO), ("patron_rasgueo", RASGUEO))
        cancion = self._cancion(key_fifths=3, key_mode="major", tempo_bpm=104)
        self.assertEqual(self._patrones_del_visor(cancion, self.alumna), [])
        self.client.force_login(self.profe)
        self._enlazar(ficha, ficha.content[0].id, cancion, seccion="Estribillo")
        self._enlazar(ficha, ficha.content[1].id, cancion)
        lista = self._patrones_del_visor(cancion, self.alumna)
        self.assertEqual(
            [p["rotulo"] for p in lista],
            ["Estribillo · 🎹 Patrón de piano", "🎸 Rasgueo de ukelele · Cuatro negras hacia abajo"],
        )
        enlaces = list(PatronDeCancion.objects.order_by("orden", "pk"))
        self.assertEqual(
            [p["url"] for p in lista],
            [reverse("musica:patron_en_el_visor", args=[e.pk]) for e in enlaces],
        )

    def test_el_patron_del_visor_sale_en_tamano_de_clase_y_en_el_tono_que_se_ve(self):
        ficha = self._ficha(("patron_rasgueo", RASGUEO))
        cancion = self._cancion(key_fifths=3, key_mode="major", tempo_bpm=104)
        self.client.force_login(self.profe)
        self._enlazar(ficha, ficha.content[0].id, cancion)
        url = reverse("musica:patron_en_el_visor", args=[PatronDeCancion.objects.get().pk])
        self.client.force_login(self.alumna)
        # Sin `tono`, la tonalidad de la canción (tres sostenidos: La).
        html = self.client.get(url).content.decode()
        self.assertIn("fa-clase", html)
        self.assertNotIn("Editar el rasgueo", html)
        (rasgueo,) = _datos_de(html, "data-patron-rasgueo")
        self.assertEqual((rasgueo["tonalidad"], rasgueo["tempo"]), ("A", 104))
        # Dos semitonos arriba, Si; tres abajo, Fa sostenido. Lo que no es un número, como si nada.
        for tono, tonalidad in (("2", "B"), ("-3", "F#"), ("x", "A"), ("", "A")):
            (rasgueo,) = _datos_de(self.client.get(url, {"tono": tono}).content.decode(), "data-patron-rasgueo")
            self.assertEqual(rasgueo["tonalidad"], tonalidad, tono)
        self.assertEqual(self.client.post(url).status_code, 405)

    def test_las_quintas_transportadas(self):
        self.assertEqual(patrones.quintas_transportadas(3, 0), 3)
        self.assertEqual(patrones.quintas_transportadas(0, 2), 2)
        self.assertEqual(patrones.quintas_transportadas(0, 1), -5)
        self.assertEqual(patrones.quintas_transportadas(0, -1), 5)
        # Si mayor (cinco sostenidos) un semitono arriba es Do; seis sostenidos se leen como seis bemoles.
        self.assertEqual(patrones.quintas_transportadas(5, 1), 0)
        self.assertEqual(patrones.quintas_transportadas(6, 0), -6)
        self.assertIsNone(patrones.quintas_transportadas(None, 3))

    def test_el_patron_de_un_libro_privado_no_sale_en_el_visor(self):
        ficha = self._ficha(("patron_rasgueo", RASGUEO))
        cancion = self._cancion(key_fifths=0, key_mode="major")
        self.client.force_login(self.profe)
        self._enlazar(ficha, ficha.content[0].id, cancion)
        url = reverse("musica:patron_en_el_visor", args=[PatronDeCancion.objects.get().pk])
        self.libro.is_private = True
        self.libro.owner = self.profe
        self.libro.save()
        self.assertEqual(self._patrones_del_visor(cancion, self.alumna), [])
        self.client.force_login(self.alumna)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(len(self._patrones_del_visor(cancion, self.profe)), 1)
        self.client.force_login(self.profe)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(reverse("musica:patron_en_el_visor", args=[10**6])).status_code, 404)
