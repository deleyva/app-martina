"""La vista previa de una página que se está creando no da error 500 (fase 138).

Mientras se crea una página en el administrador, Wagtail la pinta sin guardar:
no tiene `pk` y su slug es un UUID provisional. Una plantilla que monte un
enlace con `{% url ... page.pk %}` revienta con `NoReverseMatch` y el panel de
vista previa enseña un error en vez de la página (correos del 28-nov y del
7-dic: una ficha nueva en «Piano por progresiones» y un libro nuevo en el
índice de recursos).

Este test recorre todos los tipos de página que se pueden crear, bajo cada
padre en el que pueden colgar, y pide la vista previa con el formulario real de
«Añadir página» y con un superusuario, que es quien ve los botones de edición.
Un tipo de página nuevo entra solo en la prueba; si no hay padre para él en el
árbol de abajo, el test lo dice en vez de saltárselo.
"""

from datetime import date

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from wagtail.fields import StreamField
from wagtail.models import Page, Site, get_page_models
from wagtail.test.utils.form_data import querydict_from_html

from blogs.models import BlogIndexPage
from cms.models import HelpIndexPage, HomePage, StandardPage
from musica.models import (
    DictadoPage,
    LibroDeEstudioPage,
    LibroPage,
    MusicLibraryIndexPage,
    RecursoPage,
    SetlistPage,
)
from musica.services import audicion

User = get_user_model()

# Campos obligatorios sin valor inicial en el formulario (ArticuloPage, RecursoPage).
HOST = "vista-previa.test"

RELLENO_OBLIGATORIO = {"date": "2026-12-08", "intro": "Entradilla", "idioma": "es"}

# Un ejercicio de cada tipo que pinta `ficha.html` (los mismos valores que
# usan `test_audicion`, `test_progresiones` y `test_partituras`).
EJERCICIOS = [
    ("audiometrico", audicion.generar_audiometrico(50)),
    ("dictado_abc", {"tipo": "ritmico", "abc": "X:1\nL:1/4\nK:C\nC C C C|", "tempo": 60}),
    ("dictado_imagen", {"titulo": "Dictado 1"}),
    ("patron_piano", {"titulo": "", "progresion": "I IV", "patron": "blancas", "tonalidad": "C", "tempo": 80, "por_linea": 0}),
    ("patron_rasgueo", {"titulo": "", "progresion": "I IV", "patron": "negras", "tonalidad": "C", "tempo": 80}),
    ("partitura", {"titulo": "El riff", "instrumento": "ukelele", "tex": ":8 0.3 0.2 0.4 3.1 |", "tempo": 96}),
]


@override_settings(ALLOWED_HOSTS=["*"])
class VistaPreviaAlCrearTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        raiz = Page.get_first_root_node()
        cls.home = raiz.add_child(instance=HomePage(title="Inicio vp", slug="inicio-vp"))
        cls.estandar = cls.home.add_child(instance=StandardPage(title="Estándar vp", slug="estandar-vp"))
        cls.ayuda = cls.home.add_child(instance=HelpIndexPage(title="Ayuda vp", slug="ayuda-vp"))
        cls.biblioteca = cls.home.add_child(
            instance=MusicLibraryIndexPage(title="Biblioteca vp", slug="biblioteca-vp")
        )
        cls.libro = cls.biblioteca.add_child(instance=LibroPage(title="Libro vp", slug="libro-vp"))
        cls.setlist = cls.biblioteca.add_child(instance=SetlistPage(title="Setlist vp", slug="setlist-vp"))
        cls.departamento = raiz.add_child(instance=BlogIndexPage(title="Departamento vp", slug="departamento-vp"))
        # Un sitio propio para servir las páginas guardadas de las pruebas de contraste.
        Site.objects.create(hostname=HOST, port=80, root_page=cls.home)
        cls.padres = [
            raiz,
            cls.home,
            cls.estandar,
            cls.ayuda,
            cls.biblioteca,
            cls.libro,
            cls.setlist,
            cls.departamento,
        ]
        cls.profe = User.objects.create_superuser(email="profe-vp@example.com", password="x123456789")

    def _casos(self):
        """(modelo, padre) para cada tipo creable y cada padre del árbol que lo admite."""
        casos, sin_padre = [], []
        for modelo in get_page_models():
            if modelo is Page or not modelo.is_creatable:
                continue
            padres = [p for p in self.padres if modelo in p.specific_class.allowed_subpage_models()]
            padres = [p for p in padres if p.specific_class in modelo.allowed_parent_page_models()]
            if not padres:
                sin_padre.append(modelo._meta.label)
            casos += [(modelo, p) for p in padres]
        return casos, sin_padre

    def _vista_previa_al_crear(self, modelo, padre, modo="", extra=None):
        args = (modelo._meta.app_label, modelo._meta.model_name, padre.pk)
        html = self.client.get(reverse("wagtailadmin_pages:add", args=args)).content.decode()
        datos = querydict_from_html(html, form_id="page-edit-form")
        # Como en producción: título puesto y slug vacío, que Wagtail cambia por un UUID.
        datos["title"] = f"Nueva {modelo.__name__}"
        datos["slug"] = ""
        for clave, valor in (extra or {}).items():
            datos[clave] = valor
        # Los StreamField los pinta el JavaScript del administrador: su contador
        # no está en el HTML. Vacíos, como los manda el navegador sin bloques.
        for campo in modelo._meta.get_fields():
            if isinstance(campo, StreamField):
                datos.setdefault(f"{campo.name}-count", "0")
        # Lo obligatorio que un profesor rellena antes de mirar la vista previa.
        nombres = {c.name for c in modelo._meta.get_fields()}
        for nombre, valor in RELLENO_OBLIGATORIO.items():
            if nombre in nombres and not datos.get(nombre):
                datos[nombre] = valor
        url = reverse("wagtailadmin_pages:preview_on_add", args=args)
        r = self.client.post(url, data=datos, QUERYSTRING=f"mode={modo}")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["is_valid"], f"el formulario de {modelo.__name__} no valida: {r.json()}")
        return self.client.get(url, data={"mode": modo})

    def test_todos_los_tipos_tienen_padre_en_el_arbol_de_prueba(self):
        _, sin_padre = self._casos()
        self.assertEqual(sin_padre, [], "añade un padre para estos tipos en setUpTestData")

    def test_la_vista_previa_de_una_pagina_sin_guardar_no_da_error(self):
        self.client.force_login(self.profe)
        casos, _ = self._casos()
        self.assertGreaterEqual(len(casos), 16)
        # Se recogen todos los fallos antes de fallar: con pytest, `subTest` se
        # para en el primero y esconde el resto.
        fallos = []
        for modelo, padre in casos:
            for modo, _nombre in modelo().preview_modes:
                caso = f"{modelo.__name__} bajo {padre.specific_class.__name__} (modo {modo!r})"
                try:
                    r = self._vista_previa_al_crear(modelo, padre, modo)
                except Exception as e:  # noqa: BLE001
                    fallos.append(f"{caso}: {type(e).__name__}: {str(e).splitlines()[0]}")
                    continue
                if r.status_code != 200:
                    fallos.append(f"{caso}: HTTP {r.status_code}")
        self.assertEqual(fallos, [], "\n" + "\n".join(fallos))

    # --- Con contenido: lo que el profesor ya ha metido antes de mirar ---
    #
    # El formulario de «Añadir página» no deja meter bloques de StreamField sin
    # el JavaScript del administrador, así que aquí la página se monta en
    # código y se pinta por el mismo camino que la vista previa de Wagtail:
    # `make_preview_request`, sin `pk` y colgada de su padre.

    def _pintar_sin_guardar(self, pagina, padre):
        pagina.depth = padre.depth + 1
        pagina.path = Page._get_children_path_interval(padre.path)[1]
        pagina.slug = "3f0c6a52-uuid-provisional"
        pagina.set_url_path(padre)
        # `make_preview_request` monta una petición nueva y saca el usuario de
        # la cookie de sesión (`_get_dummy_headers` copia `HTTP_COOKIE`): sin
        # ella pinta como anónimo y los botones de edición no salen nunca.
        self.client.force_login(self.profe)
        cookie = "; ".join(f"{k}={v.value}" for k, v in self.client.cookies.items())
        request = RequestFactory().get("/", HTTP_COOKIE=cookie)
        self.assertIsNone(pagina.pk)
        r = pagina.make_preview_request(request, "")
        self.assertEqual(r.status_code, 200)
        return r.render().content.decode()

    def test_ficha_sin_guardar_con_todos_los_ejercicios(self):
        ficha = DictadoPage(title="Ficha nueva")
        for tipo, valor in EJERCICIOS:
            audicion.anadir(ficha, tipo, valor)
        html = self._pintar_sin_guardar(ficha, self.libro)
        self.assertIn("Ficha nueva", html)
        # Sin guardar no hay editor: sus botones irían a vistas por número.
        self.assertNotIn('class="fa-editor"', html)
        # Guardada, el mismo profesor sí lo ve: el arreglo no lo esconde de más.
        guardada = self.libro.add_child(instance=DictadoPage(title="Ficha guardada", content=ficha.content))
        html = self.client.get(guardada.url, HTTP_HOST=HOST).content.decode()
        self.assertIn('class="fa-editor"', html)

    def test_libro_de_estudio_sin_guardar_con_dos_capitulos(self):
        fichas = []
        for n in (1, 2):
            f = self.libro.add_child(instance=DictadoPage(title=f"Capítulo {n} vp", slug=f"capitulo-{n}-vp"))
            fichas.append(f)
        libro = LibroDeEstudioPage(title="Método nuevo", capitulos=[("pagina", f) for f in fichas])
        html = self._pintar_sin_guardar(libro, self.biblioteca)
        self.assertIn("Capítulo 1 vp", html)
        self.assertNotIn("Reordenar capítulos", html)
        guardado = self.biblioteca.add_child(
            instance=LibroDeEstudioPage(title="Método guardado", capitulos=[("pagina", f) for f in fichas])
        )
        html = self.client.get(guardado.url, HTTP_HOST=HOST).content.decode()
        self.assertIn("Reordenar capítulos", html)

    def test_cancion_sin_guardar_con_letra_y_acordes(self):
        cancion = RecursoPage(
            title="Canción nueva",
            date=date(2026, 12, 8),
            intro="Entradilla",
            chordpro="{title: Canción nueva}\n[C]Hola [G]mundo",
        )
        html = self._pintar_sin_guardar(cancion, self.libro)
        self.assertIn("Canción nueva", html)
        # La letra con acordes se ve antes de guardar; lo que va a la fila
        # guardada (pantalla completa, imprimir, biblioteca) espera.
        self.assertIn("Letra con acordes", html)
        self.assertNotIn('id="cp-completa"', html)
        guardada = self.libro.add_child(
            instance=RecursoPage(
                title="Canción guardada",
                date=date(2026, 12, 8),
                intro="Entradilla",
                chordpro=cancion.chordpro,
            )
        )
        html = self.client.get(guardada.url, HTTP_HOST=HOST).content.decode()
        self.assertIn('id="cp-completa"', html)
