"""Las fichas, también por API (fase 144).

Fija:

- C1031: leer una ficha (borrador incluido), con sus bloques en orden y número;
  sin clave 401, sin permiso 403.
- C1032: crear una ficha en un libro, con slug libre.
- C1033: añadir cualquiera de los ocho tipos en su hueco, con la validación de
  la página, devolviendo los ids nuevos.
- C1034: editar solo lo que se manda, borrar y ordenar.
- C1035: el audio de un dictado y regenerar un test, solo en su tipo.
- C1036: un campo desconocido, un dato de otro tipo o una imagen que no existe
  dan 400 con el motivo, y no se guarda nada.
- C1037: una ficha antigua se lee pero no se escribe (409).
"""

import io
import json
import random

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from wagtail.images import get_image_model
from wagtail.models import Site

from api_keys.models import APIKey
from musica.models import DictadoPage, LibroPage, MusicLibraryIndexPage
from musica.services import audicion, patrones, texto_de_ficha

User = get_user_model()


def _png(nombre="lick.png"):
    from PIL import Image as PILImage

    b = io.BytesIO()
    PILImage.new("RGB", (60, 30), "white").save(b, "PNG")
    return SimpleUploadedFile(nombre, b.getvalue(), content_type="image/png")


@override_settings(ALLOWED_HOSTS=["*"])
class ApiFichasTest(TestCase):
    def setUp(self):
        sitio = Site.objects.get(is_default_site=True)
        biblioteca = MusicLibraryIndexPage(title="Biblioteca", slug="biblio-144")
        sitio.root_page.add_child(instance=biblioteca)
        biblioteca.save_revision().publish()
        self.libro = LibroPage(title="Ukelele por progresiones", slug="ukelele-144")
        biblioteca.add_child(instance=self.libro)
        self.libro.save_revision().publish()
        self.profe = User.objects.create_superuser(email="profe-144@example.com", password="x123456789")
        self.alumna = User.objects.create_user(email="alumna-144@example.com", password="x123456789")
        self.clave = str(APIKey.objects.create(user=self.profe, name="illa").key)
        self.clave_alumna = str(APIKey.objects.create(user=self.alumna, name="alumna").key)

    # --- ayudas ---

    def _api(self, metodo, ruta, datos=None, clave=None):
        kw = {"HTTP_X_API_KEY": self.clave if clave is None else clave}
        if clave == "":
            kw = {}
        cuerpo = json.dumps(datos) if datos is not None else ""
        return self.client.generic(metodo, "/api/fichas" + ruta, cuerpo, content_type="application/json", **kw)

    def _ficha(self, bloques=()):
        ficha = DictadoPage(title="1 · Un acorde: Do", slug=f"ficha-{random.randint(0, 10**9)}")
        self.libro.add_child(instance=ficha)
        for tipo, valor in bloques:
            audicion.anadir(ficha, tipo, valor)
        ficha.save_revision().publish()
        return DictadoPage.objects.get(pk=ficha.pk)

    def _rasgueo(self, progresion="I"):
        return patrones.valor_de_patron({"progresion": progresion, "tonalidad": "C"}, tipo=patrones.RASGUEO)

    def _bloques(self, ficha):
        """`[(id, tipo, valor)]` de la última versión guardada de la ficha."""
        ficha = audicion.ficha_para_editar(DictadoPage.objects.get(pk=ficha.pk))
        return [(b["id"], b["type"], b["value"]) for b in ficha.content.raw_data]

    def _imagen(self):
        return get_image_model().objects.create(title="Do", file=_png()).pk

    # --- C1031: leer ---

    def test_leer_da_los_bloques_en_orden_con_su_numero(self):
        ficha = self._ficha([
            ("texto", {"texto": "<h2>Uno</h2>"}),
            ("patron_rasgueo", self._rasgueo("I")),
            ("imagen", {"imagen": self._imagen(), "pie": "Do"}),
            ("patron_rasgueo", self._rasgueo("I IV")),
        ])
        r = self._api("GET", f"/{ficha.pk}")
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual(d["libro"], self.libro.pk)
        self.assertTrue(d["publicada"])
        self.assertFalse(d["antigua"])
        self.assertEqual([b["tipo"] for b in d["bloques"]], ["texto", "patron_rasgueo", "imagen", "patron_rasgueo"])
        self.assertEqual([b["numero"] for b in d["bloques"]], [None, 1, None, 2])
        self.assertEqual([b["id"] for b in d["bloques"]], [i for i, _, _ in self._bloques(ficha)])
        self.assertEqual(d["bloques"][0]["valor"], {"texto": "<h2>Uno</h2>"})

    def test_leer_da_el_borrador_si_hay_cambios_sin_publicar(self):
        ficha = self._ficha([("texto", {"texto": "Publicado"})])
        audicion.anadir(ficha, "texto", {"texto": "En borrador"})
        ficha.save_revision()
        d = self._api("GET", f"/{ficha.pk}").json()
        self.assertTrue(d["cambios_sin_publicar"])
        self.assertEqual([b["valor"]["texto"] for b in d["bloques"]], ["Publicado", "En borrador"])

    def test_sin_clave_401_y_sin_permiso_403(self):
        ficha = self._ficha()
        self.assertEqual(self._api("GET", f"/{ficha.pk}", clave="").status_code, 401)
        self.assertEqual(self._api("GET", f"/{ficha.pk}", clave="no-existe").status_code, 401)
        self.assertEqual(self._api("GET", f"/{ficha.pk}", clave=self.clave_alumna).status_code, 403)
        r = self._api("POST", f"/{ficha.pk}/bloques", {"tipo": "texto", "valor": {"texto": "x"}}, clave=self.clave_alumna)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self._bloques(ficha), [])
        self.assertEqual(self._api("GET", "/999999").status_code, 404)

    def test_las_fichas_de_un_libro(self):
        a = self._ficha([("texto", {"texto": "x"})])
        b = self._ficha()
        d = self._api("GET", f"/libros/{self.libro.pk}/fichas").json()
        self.assertEqual([(f["id"], f["bloques"], f["editable"]) for f in d], [(a.pk, 1, True), (b.pk, 0, True)])
        d = self._api("GET", f"/libros/{self.libro.pk}/fichas", clave=self.clave_alumna).json()
        self.assertEqual([f["editable"] for f in d], [False, False])

    # --- C1032: crear una ficha ---

    def test_crear_una_ficha_en_un_libro(self):
        r = self._api("POST", f"/libros/{self.libro.pk}/fichas", {"titulo": "2 · I – vi"})
        self.assertEqual(r.status_code, 201, r.content)
        d = r.json()
        nueva = DictadoPage.objects.get(pk=d["id"])
        self.assertEqual(nueva.get_parent().pk, self.libro.pk)
        self.assertTrue(nueva.live)
        self.assertEqual(d["bloques"], [])
        otra = self._api("POST", f"/libros/{self.libro.pk}/fichas", {"titulo": "2 · I – vi"}).json()
        self.assertNotEqual(DictadoPage.objects.get(pk=otra["id"]).slug, nueva.slug)
        self.assertEqual(self._api("POST", f"/libros/{self.libro.pk}/fichas", {"titulo": "  "}).status_code, 400)
        r = self._api("POST", f"/libros/{self.libro.pk}/fichas", {"titulo": "x"}, clave=self.clave_alumna)
        self.assertEqual(r.status_code, 403)

    # --- C1033: añadir ---

    def test_anadir_cada_tipo_con_la_validacion_de_la_pagina(self):
        ficha = self._ficha()
        imagen = self._imagen()
        pedidos = [
            ("texto", {"texto": "<h2>La mano</h2><script>x()</script><ul><li><p>abajo</p></li></ul>"}),
            ("imagen", {"imagen": imagen, "pie": "  El acorde de Do  "}),
            ("partitura", {"instrumento": "ukelele", "titulo": "Riff"}),
            ("patron_piano", {"progresion": "1 4 5 1", "tonalidad": "C"}),
            ("patron_rasgueo", {"progresion": "I IV", "tonalidad": "C", "tempo": 90}),
            ("dictado_abc", {"tipo": "ritmico"}),
            ("dictado_imagen", {"titulo": "Escucha", "imagen": imagen}),
            ("audiometrico", {"distancia": "1/8", "cuantos": 2}),
        ]
        for tipo, valor in pedidos:
            r = self._api("POST", f"/{ficha.pk}/bloques", {"tipo": tipo, "valor": valor})
            self.assertEqual(r.status_code, 201, (tipo, r.content))
            self.assertEqual(len(r.json()["nuevos"]), 2 if tipo == "audiometrico" else 1)
            self.assertTrue(r.json()["publicada"])
        guardados = self._bloques(ficha)
        tipos = [t for _, t, _ in guardados]
        self.assertEqual(tipos, [t for t, _ in pedidos] + ["audiometrico"])
        valor = {t: v for _, t, v in guardados}
        # El mismo filtro que la página: sin la etiqueta <script> (su texto queda como texto).
        self.assertEqual(valor["texto"]["texto"], texto_de_ficha.para_guardar(pedidos[0][1]["texto"]))
        self.assertNotIn("<script", valor["texto"]["texto"])
        self.assertIn("<ul><li>abajo</li></ul>", valor["texto"]["texto"])
        self.assertEqual(valor["imagen"], {"imagen": imagen, "pie": "El acorde de Do"})
        self.assertTrue(valor["partitura"]["tex"])  # sin texto, el ejemplo del ukelele
        self.assertEqual(valor["patron_piano"]["progresion"], "I IV V I")
        self.assertEqual(valor["patron_rasgueo"]["tempo"], 90)
        self.assertEqual(valor["dictado_abc"]["tipo"], "ritmico")
        self.assertTrue(valor["dictado_abc"]["cuenta_previa"])
        self.assertEqual(valor["dictado_imagen"]["imagen"], imagen)
        self.assertEqual(valor["audiometrico"]["cents"], 25.0)
        self.assertEqual(len(valor["audiometrico"]["pares"]), audicion.PARES_POR_TEST)

    def test_anadir_en_su_hueco_sin_tocar_los_demas(self):
        ficha = self._ficha([("patron_rasgueo", self._rasgueo("I")), ("patron_rasgueo", self._rasgueo("I IV"))])
        antes = self._bloques(ficha)
        a, b = antes[0][0], antes[1][0]
        texto = {"tipo": "texto", "valor": {"texto": "x"}}
        primero = self._api("POST", f"/{ficha.pk}/bloques", {**texto, "despues_de": "inicio"}).json()["nuevos"][0]
        medio = self._api("POST", f"/{ficha.pk}/bloques", {**texto, "despues_de": a}).json()["nuevos"][0]
        ultimo = self._api("POST", f"/{ficha.pk}/bloques", texto).json()
        ids = [i for i, _, _ in self._bloques(ficha)]
        self.assertEqual(ids, [primero, a, medio, b, ultimo["nuevos"][0]])
        # Los demás, intactos; los ejercicios, numerados igual.
        despues = {i: v for i, _, v in self._bloques(ficha)}
        self.assertEqual(despues[a], antes[0][2])
        self.assertEqual(despues[b], antes[1][2])
        self.assertEqual([x["numero"] for x in ultimo["ficha"]["bloques"]], [None, 1, None, 2, None])
        r = self._api("POST", f"/{ficha.pk}/bloques", {**texto, "despues_de": "no-esta"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(len(self._bloques(ficha)), 5)

    # --- C1036: errores legibles, nada guardado ---

    def test_lo_que_no_vale_da_400_con_el_motivo_y_no_guarda(self):
        ficha = self._ficha([("texto", {"texto": "Hola"})])
        antes = self._bloques(ficha)
        revisiones = ficha.revisions.count()
        malos = [
            ({"tipo": "patron_rasgueo", "valor": {"progresion": "I V7"}}, "No entiendo «V7»"),
            ({"tipo": "patron_rasgueo", "valor": {"progression": "I V"}}, "«progression» no es un campo de patron_rasgueo"),
            ({"tipo": "patron_rasgueo", "valor": {"tempo": "90"}}, "«tempo» tiene que ser un número entero"),
            ({"tipo": "patron_rasgueo", "valor": {"tempo": True}}, "«tempo» tiene que ser un número entero"),
            ({"tipo": "dictado_abc", "valor": {"cuenta_previa": 1}}, "«cuenta_previa» tiene que ser true o false"),
            ({"tipo": "imagen", "valor": {"imagen": 999999}}, "No hay ninguna imagen 999999"),
            ({"tipo": "imagen", "valor": {"pie": "sin imagen"}}, "Falta la imagen"),
            ({"tipo": "texto", "valor": {"texto": "<p> </p>"}}, "El texto está vacío."),
            ({"tipo": "audiometrico", "valor": {}}, "Falta la distancia"),
            ({"tipo": "audiometrico", "valor": {"distancia": "1/3"}}, "Distancia desconocida"),
            ({"tipo": "partitura", "valor": {"instrumento": "violin"}}, "solo de ukelele o de piano"),
            ({"tipo": "video", "valor": {}}, "No hay bloques de tipo «video»"),
        ]
        for cuerpo, motivo in malos:
            r = self._api("POST", f"/{ficha.pk}/bloques", cuerpo)
            self.assertEqual(r.status_code, 400, (cuerpo, r.content))
            self.assertIn(motivo, r.json()["detail"], cuerpo)
        self.assertEqual(self._bloques(ficha), antes)
        self.assertEqual(ficha.revisions.count(), revisiones)

    # --- C1034: editar, borrar, ordenar ---

    def test_editar_solo_cambia_lo_que_se_manda(self):
        ficha = self._ficha([
            ("patron_rasgueo", {**self._rasgueo("I IV"), "titulo": "Mi rasgueo", "tempo": 90}),
            ("texto", {"texto": "Llano"}),
            ("partitura", {"titulo": "Riff", "instrumento": "piano", "tex": "\\track C4.4", "tempo": 80}),
        ])
        (rasgueo, _, antes), (texto, _, _), (partitura, _, _) = self._bloques(ficha)
        r = self._api("PATCH", f"/{ficha.pk}/bloques/{rasgueo}", {"valor": {"tempo": 120}})
        self.assertEqual(r.status_code, 200, r.content)
        ahora = {i: v for i, _, v in self._bloques(ficha)}
        self.assertEqual(ahora[rasgueo], {**antes, "tempo": 120})
        self._api("PATCH", f"/{ficha.pk}/bloques/{texto}", {"valor": {"texto": "<h3>Ya</h3><script>x</script>"}})
        self._api("PATCH", f"/{ficha.pk}/bloques/{partitura}", {"valor": {"titulo": "Otro"}})
        ahora = {i: v for i, _, v in self._bloques(ficha)}
        self.assertEqual(ahora[texto], {"texto": texto_de_ficha.para_guardar("<h3>Ya</h3><script>x</script>")})
        self.assertNotIn("<script", ahora[texto]["texto"])
        self.assertEqual(ahora[partitura]["tex"], "\\track C4.4")
        self.assertEqual(ahora[partitura]["titulo"], "Otro")
        # Un campo que no es de su tipo no entra, y un bloque que no está da 404.
        r = self._api("PATCH", f"/{ficha.pk}/bloques/{texto}", {"valor": {"tempo": 3}})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self._api("PATCH", f"/{ficha.pk}/bloques/no-esta", {"valor": {}}).status_code, 404)

    def test_borrar_y_ordenar(self):
        ficha = self._ficha([("texto", {"texto": t}) for t in ("a", "b", "c")])
        a, b, c = [i for i, _, _ in self._bloques(ficha)]
        self.assertEqual(self._api("DELETE", f"/{ficha.pk}/bloques/{b}").status_code, 200)
        self.assertEqual([i for i, _, _ in self._bloques(ficha)], [a, c])
        r = self._api("PUT", f"/{ficha.pk}/orden", {"ids": [c, a]})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual([i for i, _, _ in self._bloques(ficha)], [c, a])
        for ids, motivo in (([c], "faltan"), ([c, a, b], "no están en la ficha"), ([c, a, a], "repetidos")):
            r = self._api("PUT", f"/{ficha.pk}/orden", {"ids": ids})
            self.assertEqual(r.status_code, 400, ids)
            self.assertIn(motivo, r.json()["detail"])
        self.assertEqual([i for i, _, _ in self._bloques(ficha)], [c, a])
        self.assertEqual(self._api("DELETE", f"/{ficha.pk}/bloques/{b}").status_code, 404)

    # --- C1035: audio y regenerar ---

    def test_audio_de_un_dictado_y_regenerar_un_test(self):
        ficha = self._ficha([
            ("dictado_abc", {"titulo": "", "tipo": "melodico", "abc": "X:1\nK:C\nC4|]", "tempo": 60,
                             "timbre": "", "repeticiones": 2, "silencio": 10, "cuenta_previa": True, "audio": None}),
            ("audiometrico", audicion.generar_audiometrico(50.0, rng=random.Random(1))),
            ("texto", {"texto": "x"}),
        ])
        (dictado, _, _), (test, _, antes), (texto, _, _) = self._bloques(ficha)
        audio = SimpleUploadedFile("toma.mp3", b"ID3audio", content_type="audio/mpeg")
        r = self.client.post(f"/api/fichas/{ficha.pk}/bloques/{dictado}/audio", {"archivo": audio},
                             HTTP_X_API_KEY=self.clave)
        self.assertEqual(r.status_code, 200, r.content)
        documento = r.json()["audio"]
        self.assertEqual({i: v for i, _, v in self._bloques(ficha)}[dictado]["audio"], documento)
        # Editar el dictado no le quita el audio.
        self._api("PATCH", f"/{ficha.pk}/bloques/{dictado}", {"valor": {"tempo": 90}})
        self.assertEqual({i: v for i, _, v in self._bloques(ficha)}[dictado]["audio"], documento)
        self.assertEqual(self._api("DELETE", f"/{ficha.pk}/bloques/{dictado}/audio").status_code, 200)
        self.assertIsNone({i: v for i, _, v in self._bloques(ficha)}[dictado]["audio"])
        otro = SimpleUploadedFile("toma.mp3", b"ID3audio", content_type="audio/mpeg")
        r = self.client.post(f"/api/fichas/{ficha.pk}/bloques/{texto}/audio", {"archivo": otro},
                             HTTP_X_API_KEY=self.clave)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self._api("POST", f"/{ficha.pk}/bloques/{test}/regenerar").status_code, 200)
        ahora = {i: v for i, _, v in self._bloques(ficha)}[test]
        self.assertEqual(ahora["cents"], antes["cents"])
        self.assertNotEqual(ahora["pares"], antes["pares"])
        self.assertEqual(self._api("POST", f"/{ficha.pk}/bloques/{texto}/regenerar").status_code, 400)
        self.assertEqual({i: v for i, _, v in self._bloques(ficha)}[texto], {"texto": "x"})

    # --- C1037: ficha antigua ---

    def test_una_ficha_antigua_se_lee_pero_no_se_escribe(self):
        ficha = self._ficha([("audio", {})])
        d = self._api("GET", f"/{ficha.pk}").json()
        self.assertTrue(d["antigua"])
        r = self._api("POST", f"/{ficha.pk}/bloques", {"tipo": "texto", "valor": {"texto": "x"}})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(len(self._bloques(ficha)), 1)
