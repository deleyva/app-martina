"""Textos e imágenes entre los ejercicios de una ficha (fase 142).

Fija:

- C1016: un texto o una imagen no es un ejercicio. No lleva número, no entra en
  `material_por_ejercicio` (lo que un libro ofrece a una clase) y no vuelve
  «antigua» la ficha, que es lo que la haría entrar entera en clase.
- C1017: una ficha de ukelele o de piano se sigue rotulando así con textos e
  imágenes dentro.
- C1018: quien puede editar la página añade, edita, mueve y borra textos e
  imágenes desde la propia ficha; quien no puede, no.
- C1019 (la parte que se ve en el HTML): se pintan en su sitio, entre los
  ejercicios, y no salen cuando se proyecta un ejercicio suelto.
"""

import io
import random

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.test import TestCase, override_settings
from django.urls import reverse
from wagtail.models import Site

from musica.models import DictadoPage, LibroPage, MusicLibraryIndexPage
from musica.services import audicion

User = get_user_model()

def _png(nombre="lick.png"):
    from PIL import Image as PILImage

    b = io.BytesIO()
    PILImage.new("RGB", (60, 30), "white").save(b, "PNG")
    return SimpleUploadedFile(nombre, b.getvalue(), content_type="image/png")


@override_settings(ALLOWED_HOSTS=["*"])
class AcompanamientoTest(TestCase):
    def setUp(self):
        self.sitio = Site.objects.get(is_default_site=True)
        biblioteca = MusicLibraryIndexPage(title="Biblioteca", slug="biblio-acomp")
        self.sitio.root_page.add_child(instance=biblioteca)
        biblioteca.save_revision().publish()
        self.libro = LibroPage(title="Ukelele por progresiones", slug="ukelele-acomp")
        biblioteca.add_child(instance=self.libro)
        self.libro.save_revision().publish()
        self.profe = User.objects.create_superuser(email="profe-acomp@example.com", password="x123456789")
        self.alumna = User.objects.create_user(email="alumna-acomp@example.com", password="x123456789")

    def _ficha(self, bloques=()):
        ficha = DictadoPage(title="1 · Un acorde: Do", slug=f"ficha-{random.randint(0, 10**9)}")
        self.libro.add_child(instance=ficha)
        for tipo, valor in bloques:
            audicion.anadir(ficha, tipo, valor)
        ficha.save_revision().publish()
        return DictadoPage.objects.get(pk=ficha.pk)

    def _rasgueo(self):
        from musica.services import patrones

        # Sin «patron», el primero del catálogo de rasgueos.
        return patrones.valor_de_patron({"progresion": "I", "tonalidad": "C"}, tipo=patrones.RASGUEO)

    def _imagen_id(self):
        from wagtail.images import get_image_model

        Imagen = get_image_model()
        imagen = Imagen(title="Lick")
        imagen.file.save("lick.png", _png(), save=False)
        imagen.save()
        return imagen.pk

    def _html(self, ficha, user=None):
        if user:
            self.client.force_login(user)
        r = self.client.get(ficha.url, follow=True, HTTP_HOST=self.sitio.hostname)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    # --- C1016 ---

    def test_texto_e_imagen_no_son_ejercicios_ni_material_ni_vuelven_antigua_la_ficha(self):
        rasgueo = self._rasgueo()
        ficha = self._ficha([
            ("texto", {"texto": "Primero la mano derecha."}),
            ("patron_rasgueo", rasgueo),
            ("imagen", {"imagen": self._imagen_id(), "pie": "La posición de Do"}),
            ("patron_rasgueo", rasgueo),
        ])
        self.assertFalse(ficha.es_antigua)
        numeros = [(b.block_type, n) for b, n in ficha.ejercicios()]
        self.assertEqual(
            numeros, [("texto", None), ("patron_rasgueo", 1), ("imagen", None), ("patron_rasgueo", 2)]
        )
        material = ficha.material_por_ejercicio()
        self.assertEqual(len(material), 2)
        ids_de_ejercicio = {b.id for b in ficha.content if b.block_type == "patron_rasgueo"}
        self.assertEqual({e.bloque_id for e in material}, ids_de_ejercicio)

    def test_un_bloque_suelto_de_verdad_sigue_volviendo_antigua_la_ficha(self):
        ficha = self._ficha([("texto", {"texto": "Hola"}), ("audio", {})])
        self.assertTrue(ficha.es_antigua)

    # --- C1017 ---

    def test_la_ficha_de_ukelele_se_sigue_rotulando_asi_con_texto_e_imagen(self):
        ficha = self._ficha([
            ("texto", {"texto": "Explicación"}),
            ("patron_rasgueo", self._rasgueo()),
            ("imagen", {"imagen": self._imagen_id(), "pie": ""}),
        ])
        self.assertTrue(ficha.es_ficha_de_ukelele)
        self.assertFalse(ficha.es_ficha_de_piano)
        # Solo texto no es ficha de ukelele: no hay nada que rotular.
        self.assertFalse(self._ficha([("texto", {"texto": "Solo texto"})]).es_ficha_de_ukelele)

    # --- C1018 ---

    def test_anadir_editar_mover_y_borrar_un_texto(self):
        ficha = self._ficha([("patron_rasgueo", self._rasgueo())])
        self.client.force_login(self.profe)
        r = self.client.post(reverse("musica:anadir_texto", args=[ficha.pk]), {"texto": "Rasguea hacia abajo.\n\nCuenta en voz alta."})
        self.assertEqual(r.status_code, 302)
        ficha = DictadoPage.objects.get(pk=ficha.pk)
        self.assertEqual([b.block_type for b in ficha.content], ["patron_rasgueo", "texto"])
        texto_id = ficha.content[1].id

        # Se sube por encima del ejercicio, con la vista de mover de siempre.
        self.client.post(reverse("musica:mover_ejercicio", args=[ficha.pk, texto_id]), {"hacia": "arriba"})
        ficha = DictadoPage.objects.get(pk=ficha.pk)
        self.assertEqual([b.block_type for b in ficha.content], ["texto", "patron_rasgueo"])

        r = self.client.post(reverse("musica:editar_texto", args=[ficha.pk, texto_id]), {"texto": "Otro texto"})
        self.assertEqual(r.status_code, 302)
        ficha = DictadoPage.objects.get(pk=ficha.pk)
        # Desde la fase 143 se guarda con formato: el texto llano llega en párrafos.
        self.assertEqual(ficha.content[0].value["texto"].source, "<p>Otro texto</p>")
        self.assertEqual(ficha.content[0].id, texto_id)

        # Vacío no se guarda, y con HTMX vuelve la ficha con el motivo.
        r = self.client.post(reverse("musica:editar_texto", args=[ficha.pk, texto_id]), {"texto": "  "}, HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 200)
        self.assertIn("El texto está vacío.", r.content.decode())
        self.assertEqual(DictadoPage.objects.get(pk=ficha.pk).content[0].value["texto"].source, "<p>Otro texto</p>")

        # Editar como texto lo que es un ejercicio da 404 y no toca nada.
        rasgueo_id = ficha.content[1].id
        r = self.client.post(reverse("musica:editar_texto", args=[ficha.pk, rasgueo_id]), {"texto": "x"})
        self.assertEqual(r.status_code, 404)

        self.client.post(reverse("musica:borrar_ejercicio", args=[ficha.pk, texto_id]))
        ficha = DictadoPage.objects.get(pk=ficha.pk)
        self.assertEqual([b.block_type for b in ficha.content], ["patron_rasgueo"])

    def test_anadir_y_editar_una_imagen_con_pie(self):
        ficha = self._ficha([("patron_rasgueo", self._rasgueo())])
        self.client.force_login(self.profe)
        r = self.client.post(reverse("musica:anadir_imagen", args=[ficha.pk]), {"imagen": _png(), "pie": "La mano en Do"})
        self.assertEqual(r.status_code, 302)
        bloque = DictadoPage.objects.get(pk=ficha.pk).content[1]
        self.assertEqual(bloque.block_type, "imagen")
        self.assertEqual(bloque.value["pie"], "La mano en Do")
        imagen_antes = bloque.value["imagen"].pk

        # Cambiar solo el pie deja la imagen.
        self.client.post(reverse("musica:editar_imagen", args=[ficha.pk, bloque.id]), {"pie": "Do mayor"})
        bloque = DictadoPage.objects.get(pk=ficha.pk).content[1]
        self.assertEqual((bloque.value["pie"], bloque.value["imagen"].pk), ("Do mayor", imagen_antes))

        # Con fichero nuevo, la imagen cambia.
        self.client.post(reverse("musica:editar_imagen", args=[ficha.pk, bloque.id]), {"pie": "Do mayor", "imagen": _png("otra.png")})
        bloque = DictadoPage.objects.get(pk=ficha.pk).content[1]
        self.assertNotEqual(bloque.value["imagen"].pk, imagen_antes)

        # Sin imagen, o con algo que no lo es, no se añade nada.
        r = self.client.post(reverse("musica:anadir_imagen", args=[ficha.pk]), {"pie": "x"})
        self.assertEqual(r.status_code, 400)
        falsa = SimpleUploadedFile("x.exe", b"MZ", content_type="application/octet-stream")
        r = self.client.post(reverse("musica:anadir_imagen", args=[ficha.pk]), {"imagen": falsa})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(len(DictadoPage.objects.get(pk=ficha.pk).content), 2)

    def test_la_alumna_no_puede_anadir_ni_editar(self):
        ficha = self._ficha([("texto", {"texto": "Original"})])
        texto_id = ficha.content[0].id
        self.client.force_login(self.alumna)
        self.assertEqual(self.client.post(reverse("musica:anadir_texto", args=[ficha.pk]), {"texto": "x"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("musica:editar_texto", args=[ficha.pk, texto_id]), {"texto": "x"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("musica:anadir_imagen", args=[ficha.pk]), {"imagen": _png()}).status_code, 403)
        self.assertEqual(DictadoPage.objects.get(pk=ficha.pk).content[0].value["texto"].source, "Original")

    # --- C1019 (HTML) ---

    def test_se_pintan_en_su_sitio_y_con_editor_solo_para_quien_edita(self):
        ficha = self._ficha([
            ("texto", {"texto": "Primero la mano derecha.\n\nVer https://example.com/lick"}),
            ("patron_rasgueo", self._rasgueo()),
            ("imagen", {"imagen": self._imagen_id(), "pie": "La posición de Do"}),
        ])
        html = self._html(ficha, self.profe)
        self.assertIn("<p>Primero la mano derecha.</p>", html)
        self.assertIn('href="https://example.com/lick"', html)
        self.assertIn("La posición de Do", html)
        self.assertIn("✎ Editar el texto", html)
        self.assertIn("＋ Texto", html)
        self.assertIn("＋ Imagen", html)
        # El orden de la ficha: texto, ejercicio 1, imagen.
        self.assertLess(html.index("Primero la mano derecha"), html.index('class="fa-numero">1<'))
        self.assertLess(html.index('class="fa-numero">1<'), html.index("La posición de Do"))
        self.assertNotIn('class="fa-numero">2<', html)

        self.client.logout()
        html = self._html(ficha, self.alumna)
        self.assertIn("Primero la mano derecha.", html)
        self.assertNotIn("✎ Editar el texto", html)
        self.assertNotIn("＋ Texto", html)

    def test_un_ejercicio_proyectado_suelto_no_lleva_el_texto(self):
        ficha = self._ficha([("texto", {"texto": "Solo en la ficha"}), ("patron_rasgueo", self._rasgueo())])
        rasgueo_id = ficha.content[1].id
        html = render_to_string(
            "musica/partials/ficha.html", {"ficha": ficha, "solo": rasgueo_id, "modo": "clase", "puede_editar": False}
        )
        self.assertNotIn("Solo en la ficha", html)
        self.assertIn('class="fa-numero">1<', html)
