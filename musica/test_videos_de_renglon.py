"""Vídeos de renglón e invitados de un libro (fase 151).

Fija:

- Un libro privado lo ven su dueño y sus invitados, y nadie más.
- Un invitado de fuera del centro entra con contraseña, y el candado de la app
  solo le abre su libro y los vídeos.
- Sube vídeos quien es dueño, invitado o editor; cada uno borra lo suyo.
- El fichero solo sale por la vista, con rangos, y a quien puede ver la canción.
- Comprimir deja el comprimido y borra el original; si falla, el original se queda.
"""

import shutil
import tempfile
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from wagtail.models import Site

from martina_bescos_app.middleware import AppsAccessMiddleware
from martina_bescos_app.users.adapters import AccountAdapter
from musica import tasks
from musica.models import (
    InvitadoDeLibro,
    LibroPage,
    MusicLibraryIndexPage,
    RecursoPage,
    VideoDeRenglon,
)

User = get_user_model()
MEDIA = tempfile.mkdtemp(prefix="videos-test-")
CHORDPRO = "{start_of_verse}\n[G]Uno dos [Em]tres\n[C]Cuatro\n{end_of_verse}"
BYTES = b"\x00\x00\x00\x18ftypmp42" + bytes(range(200))


def mp4(nombre="toma.mp4"):
    return SimpleUploadedFile(nombre, BYTES, content_type="video/mp4")


@override_settings(ALLOWED_HOSTS=["*"], MEDIA_ROOT=MEDIA, VIDEOS_POR_NGINX=False)
class VideosDeRenglonTest(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.sitio = Site.objects.get(is_default_site=True)
        self.dueno = User.objects.create_user(email="dueno-vid@example.com", password="x123456789")
        self.quique = User.objects.create_user(email="quique-vid@example.com", password="x123456789")
        self.otro = User.objects.create_user(email="otro-vid@example.com", password="x123456789")

        biblioteca = MusicLibraryIndexPage(title="Biblioteca", slug="biblio-videos")
        self.sitio.root_page.add_child(instance=biblioteca)
        biblioteca.save_revision().publish()
        self.libro = LibroPage(title="Repertorio", slug="repertorio-vid", is_private=True, owner=self.dueno)
        biblioteca.add_child(instance=self.libro)
        self.libro.save_revision().publish()
        self.cancion = RecursoPage(
            title="Salir", slug="salir-vid", date="2026-12-19", intro="x", body="<p>c</p>",
            chordpro=CHORDPRO, is_private=True, owner=self.dueno,
        )
        self.libro.add_child(instance=self.cancion)
        self.cancion.save_revision().publish()
        InvitadoDeLibro.objects.create(libro=self.libro, usuario=self.quique, invitado_por=self.dueno)

    def get(self, url, **extra):
        return self.client.get(url, HTTP_HOST=self.sitio.hostname, **extra)

    def subir(self, **datos):
        cuerpo = {"etiqueta": "Guitarra 1", "texto": "uno dos tres", "ocurrencia": "0", "indice": "0"}
        cuerpo.update(datos)
        if "archivo" not in cuerpo and "enlace" not in cuerpo:
            cuerpo["archivo"] = mp4()
        # La compresión se encola al confirmar la transacción: aquí se ejecuta
        # al salir del bloque, como pasará en producción tras la respuesta.
        with mock.patch.object(tasks, "comprimir", return_value="no hay ffmpeg en los tests"):
            with self.captureOnCommitCallbacks(execute=True):
                return self.client.post(reverse("musica:video_subir", args=[self.cancion.pk]), cuerpo)

    # ── Quién ve el libro ──

    def test_el_libro_privado_lo_ven_el_dueno_y_el_invitado_y_nadie_mas(self):
        for usuario, estado in ((self.dueno, 200), (self.quique, 200), (self.otro, 403)):
            self.client.force_login(usuario)
            self.assertEqual(self.get(self.libro.url).status_code, estado, usuario.email)
            self.assertEqual(self.get(self.cancion.url).status_code, estado, usuario.email)

    def test_el_invitado_ve_los_capitulos_en_el_libro(self):
        self.client.force_login(self.quique)
        self.assertContains(self.get(self.libro.url), "Salir")

    def test_quitar_la_invitacion_cierra_el_libro(self):
        InvitadoDeLibro.objects.all().delete()
        self.client.force_login(self.quique)
        self.assertEqual(self.get(self.cancion.url).status_code, 403)

    # ── Entrar y el candado ──

    def test_el_invitado_de_fuera_entra_con_contrasena_y_el_no_invitado_no(self):
        peticion = RequestFactory().get("/")
        peticion.session = {}
        adaptador = AccountAdapter()
        self.assertTrue(adaptador._login_permitido(peticion, self.quique))
        self.assertFalse(adaptador._login_permitido(peticion, self.otro))

    @override_settings(APPS_CANDADO=True)
    def test_el_candado_abre_al_invitado_su_libro_y_los_videos_y_nada_mas(self):
        candado = AppsAccessMiddleware(lambda r: None)

        def cierra(usuario, ruta):
            peticion = RequestFactory().get(ruta, HTTP_HOST=self.sitio.hostname)
            peticion.user = User.objects.get(pk=usuario.pk)
            return candado.cierra(peticion)

        ruta_libro = self.libro.get_url_parts()[2]
        self.assertFalse(cierra(self.quique, ruta_libro))
        self.assertFalse(cierra(self.quique, self.cancion.get_url_parts()[2]))
        self.assertFalse(cierra(self.quique, reverse("musica:videos_de_recurso", args=[self.cancion.pk])))
        self.assertTrue(cierra(self.quique, "/my-library/todo/"))
        self.assertTrue(cierra(self.quique, "/"))
        self.assertTrue(cierra(self.quique, reverse("musica:guardar_chordpro", args=[self.cancion.pk])))
        self.assertTrue(cierra(self.otro, ruta_libro))

    @override_settings(APPS_CANDADO=True)
    def test_en_la_portada_al_invitado_se_le_lleva_a_su_libro(self):
        self.client.force_login(self.quique)
        respuesta = self.get("/")
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta["Location"], self.libro.get_url_parts()[2])

    # ── Invitar ──

    def test_solo_el_dueno_invita_y_al_nuevo_se_le_crea_cuenta_y_se_le_escribe(self):
        url = reverse("musica:invitar_a_libro", args=[self.libro.pk])
        self.client.force_login(self.quique)
        self.assertEqual(self.client.post(url, {"correo": "x@example.com"}).status_code, 403)

        self.client.force_login(self.dueno)
        respuesta = self.client.post(url, {"correo": "Nueva@Example.com", "nombre": "Nueva"})
        self.assertEqual(respuesta.status_code, 200)
        nueva = User.objects.get(email="nueva@example.com")
        self.assertFalse(nueva.acceso_con_contrasena)  # no se le abre la app entera
        self.assertTrue(InvitadoDeLibro.objects.filter(libro=self.libro, usuario=nueva).exists())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("nueva@example.com", mail.outbox[0].to)
        self.assertIn(reverse("account_reset_password"), mail.outbox[0].body)

        # Otra vez: ni duplica ni vuelve a escribir.
        self.assertFalse(self.client.post(url, {"correo": "nueva@example.com"}).json()["creada"])
        self.assertEqual(len(mail.outbox), 1)

    def test_quitar_invitado_solo_el_dueno(self):
        invitacion = InvitadoDeLibro.objects.get(usuario=self.quique)
        url = reverse("musica:quitar_invitado", args=[invitacion.pk])
        self.client.force_login(self.quique)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.force_login(self.dueno)
        self.assertEqual(self.client.post(url).json()["invitados"], [])

    def test_la_persona_invitada_pide_su_contrasena_y_entra_con_ella(self):
        """El camino entero de alguien de fuera: invitación, correo y entrar."""
        self.client.force_login(self.dueno)
        self.client.post(reverse("musica:invitar_a_libro", args=[self.libro.pk]), {"correo": "kike@example.com"})
        self.client.logout()
        kike = User.objects.get(email="kike@example.com")

        # Pide el correo de «poner contraseña» y le llega.
        mail.outbox.clear()
        self.client.post(reverse("account_reset_password"), {"email": "kike@example.com"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("kike@example.com", mail.outbox[0].to)

        # Con la contraseña puesta, entra por el formulario.
        kike.set_password("una-clave-larga-de-prueba")
        kike.save()
        respuesta = self.client.post(
            reverse("account_login"), {"login": "kike@example.com", "password": "una-clave-larga-de-prueba"}
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertNotEqual(respuesta["Location"], reverse("account_login"))
        self.assertTrue(respuesta.wsgi_request.user.is_authenticated)

        # Y sin invitación, la misma cuenta ya no entra.
        self.client.logout()
        InvitadoDeLibro.objects.filter(usuario=kike).delete()
        respuesta = self.client.post(
            reverse("account_login"), {"login": "kike@example.com", "password": "una-clave-larga-de-prueba"},
            raise_request_exception=False,
        )
        self.assertFalse(respuesta.wsgi_request.user.is_authenticated)

    # ── Subir, listar, cambiar, borrar ──

    def test_suben_el_dueno_y_el_invitado_y_no_el_de_fuera(self):
        self.client.force_login(self.otro)
        self.assertEqual(self.subir().status_code, 403)
        self.client.logout()
        self.assertEqual(self.subir().status_code, 403)
        for usuario in (self.dueno, self.quique):
            self.client.force_login(usuario)
            self.assertEqual(self.subir().status_code, 201, usuario.email)
        self.assertEqual(VideoDeRenglon.objects.count(), 2)

    def test_subir_valida_etiqueta_fichero_y_enlace(self):
        self.client.force_login(self.quique)
        self.assertEqual(self.subir(etiqueta="  ").status_code, 400)
        self.assertEqual(self.subir(archivo=SimpleUploadedFile("x.exe", b"MZ")).status_code, 400)
        self.assertEqual(self.subir(enlace="https://example.com/video").status_code, 400)
        respuesta = self.subir(enlace="https://youtu.be/dQw4w9WgXcQ", etiqueta="  guitarra   2 ")
        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(respuesta.json()["youtube"], "dQw4w9WgXcQ")
        self.assertEqual(respuesta.json()["etiqueta"], "guitarra 2")
        self.assertEqual(respuesta.json()["estado"], "listo")

    def test_la_compresion_se_encola_al_confirmar_y_no_antes(self):
        """Huey es otro proceso: antes del commit no encontraría el vídeo."""
        self.client.force_login(self.quique)
        with mock.patch("musica.tasks.comprimir_video_de_renglon") as tarea:
            with self.captureOnCommitCallbacks(execute=False) as pendientes:
                respuesta = self.client.post(
                    reverse("musica:video_subir", args=[self.cancion.pk]),
                    {"etiqueta": "Guitarra 1", "texto": "x", "ocurrencia": "0", "indice": "0", "archivo": mp4()},
                )
            self.assertEqual(respuesta.json()["estado"], "pendiente")
            tarea.assert_not_called()
            self.assertEqual(len(pendientes), 1)
            pendientes[0]()
            tarea.assert_called_once_with(respuesta.json()["id"])

    def test_la_lista_trae_videos_etiquetas_y_permisos(self):
        self.client.force_login(self.quique)
        self.subir(etiqueta="Bajo")
        self.client.force_login(self.dueno)
        datos = self.get(reverse("musica:videos_de_recurso", args=[self.cancion.pk])).json()
        self.assertEqual(datos["etiquetas"], ["Guitarra 1", "Guitarra 2", "Bajo"])
        self.assertTrue(datos["puede_subir"])
        self.assertEqual(datos["videos"][0]["texto"], "uno dos tres")
        self.assertTrue(datos["videos"][0]["puede_borrar"])  # el dueño borra todo

        self.client.force_login(self.otro)
        self.assertEqual(self.get(reverse("musica:videos_de_recurso", args=[self.cancion.pk])).status_code, 403)

    def test_cada_uno_borra_lo_suyo_y_el_dueno_todo(self):
        self.client.force_login(self.dueno)
        del_dueno = self.subir().json()
        self.client.force_login(self.quique)
        de_quique = self.subir().json()
        self.assertEqual(self.client.post(del_dueno["borrar"]).status_code, 403)
        guardado = self.client.post(de_quique["guardar"], '{"etiqueta": "Guitarra 2"}', content_type="application/json")
        self.assertEqual(guardado.json()["etiqueta"], "Guitarra 2")
        self.client.force_login(self.dueno)
        self.assertEqual(self.client.post(de_quique["borrar"]).status_code, 200)
        self.assertEqual(VideoDeRenglon.objects.count(), 1)

    def test_borrar_el_video_borra_su_fichero(self):
        self.client.force_login(self.quique)
        video = VideoDeRenglon.objects.get(pk=self.subir().json()["id"])
        ruta = video.archivo.path
        video.delete()
        self.assertFalse(__import__("os").path.exists(ruta))

    # ── Ver ──

    def test_el_fichero_sale_por_la_vista_con_rangos_y_solo_a_quien_ve_la_cancion(self):
        self.client.force_login(self.quique)
        ver = self.subir().json()["ver"]
        entero = self.get(ver)
        self.assertEqual(b"".join(entero.streaming_content), BYTES)
        trozo = self.get(ver, HTTP_RANGE="bytes=10-19")
        self.assertEqual(trozo.status_code, 206)
        self.assertEqual(trozo.content, BYTES[10:20])
        self.assertEqual(trozo["Content-Range"], f"bytes 10-19/{len(BYTES)}")
        self.assertEqual(self.get(ver, HTTP_RANGE="bytes=-5").content, BYTES[-5:])
        self.assertEqual(self.get(ver, HTTP_RANGE="bytes=99999-").status_code, 416)

        self.client.force_login(self.otro)
        self.assertEqual(self.get(ver).status_code, 404)
        self.client.logout()
        self.assertEqual(self.get(ver).status_code, 404)

    @override_settings(VIDEOS_POR_NGINX=True)
    def test_en_produccion_lo_entrega_nginx(self):
        self.client.force_login(self.quique)
        video = VideoDeRenglon.objects.get(pk=self.subir().json()["id"])
        respuesta = self.get(reverse("musica:video_ver", args=[video.pk]))
        self.assertEqual(respuesta["X-Accel-Redirect"], "/media/" + video.archivo.name)
        self.assertTrue(video.archivo.name.startswith("videos_renglon/"))
        self.assertEqual(respuesta.content, b"")

    # ── Comprimir ──

    def test_comprimir_guarda_el_comprimido_y_borra_el_original(self):
        self.client.force_login(self.quique)
        video = VideoDeRenglon.objects.get(pk=self.subir().json()["id"])
        self.assertEqual(video.estado, VideoDeRenglon.FALLIDO)  # el ffmpeg de mentira falló
        original = video.archivo.path

        def ffmpeg_de_mentira(entrada, salida):
            with open(salida, "wb") as f:
                f.write(b"pequeno")
            return ""

        with mock.patch.object(tasks, "comprimir", side_effect=ffmpeg_de_mentira):
            tasks.comprimir_video_de_renglon.call_local(video.pk)
        video.refresh_from_db()
        self.assertEqual(video.estado, VideoDeRenglon.LISTO)
        self.assertFalse(video.archivo)
        self.assertEqual(video.bytes_comprimido, 7)
        self.assertFalse(__import__("os").path.exists(original))
        self.assertEqual(b"".join(self.get(video.a_json()["ver"]).streaming_content), b"pequeno")

    def test_si_comprimir_falla_el_original_se_queda_y_se_sigue_viendo(self):
        self.client.force_login(self.quique)
        datos = self.subir().json()
        self.assertEqual(VideoDeRenglon.objects.get(pk=datos["id"]).estado, VideoDeRenglon.FALLIDO)
        self.assertEqual(self.get(datos["ver"]).status_code, 200)

    def test_la_orden_de_ffmpeg_es_la_ligera(self):
        orden = " ".join(tasks.ORDEN_FFMPEG)
        for trozo in ("nice -n 15", "-threads 1", "-preset veryfast", "min(480,ih)"):
            self.assertIn(trozo, orden)

    # ── La página ──

    def test_la_cancion_lleva_el_desplegable_de_videos(self):
        self.client.force_login(self.quique)
        html = self.get(self.cancion.url).content.decode()
        self.assertIn('id="cp-videos"', html)
        self.assertIn("js/videos_renglon.js", html)

    def test_la_caja_de_invitados_solo_la_ve_el_dueno(self):
        self.client.force_login(self.dueno)
        self.assertContains(self.get(self.libro.url), 'id="invitados"')
        self.client.force_login(self.quique)
        self.assertNotContains(self.get(self.libro.url), 'id="invitados"')
