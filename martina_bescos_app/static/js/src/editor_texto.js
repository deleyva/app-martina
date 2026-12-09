// El editor del texto de las fichas (fase 143, 2026-12-09).
//
// Cambia el <textarea name="texto"> de cada [data-editor-texto] por Tiptap con
// una barra de botones: Encabezado 1 y 2, negrita, cursiva, las dos listas y
// el enlace. Son las siete opciones que guarda el servidor
// (`FORMATO_DE_TEXTO` en `musica/models.py`); lo demás, el servidor lo quitaría,
// así que aquí no se ofrece. «Encabezado 1» es <h2> y «Encabezado 2», <h3>: el
// <h1> es el título de la página.
//
// Al teclear también vale Markdown, como en Obsidian: «# » y «## » al principio
// de una línea dan los encabezados, «- » una lista y «1. » una numerada.
//
// El HTML vuelve al <textarea> en cada cambio, porque HTMX lee el formulario al
// mandarlo. El <textarea> queda escondido y sin `required`: un campo obligatorio
// escondido bloquea el envío sin decir nada; si el texto está vacío, lo dice el
// servidor.

import { Editor, textblockTypeInputRule } from "@tiptap/core";
import StarterKit from "@tiptap/starter-kit";
import Heading from "@tiptap/extension-heading";
import { Placeholder } from "@tiptap/extensions";

// Los niveles del editor (h2, h3) con los atajos de Obsidian («# », «## »).
export const NIVELES = { "Encabezado 1": 2, "Encabezado 2": 3 };
export const ATAJO_ENCABEZADO_1 = /^#\s$/;
export const ATAJO_ENCABEZADO_2 = /^##\s$/;

const Encabezado = Heading.extend({
  addInputRules() {
    return [
      textblockTypeInputRule({ find: ATAJO_ENCABEZADO_1, type: this.type, getAttributes: { level: 2 } }),
      textblockTypeInputRule({ find: ATAJO_ENCABEZADO_2, type: this.type, getAttributes: { level: 3 } }),
    ];
  },
}).configure({ levels: [2, 3] });

// Un enlace sin protocolo («apps.iesmartinabescos.es») se entiende como https.
// Solo http, https y mailto: lo demás (javascript:…) no es un enlace.
export function normalizarEnlace(texto) {
  const limpio = (texto || "").trim();
  if (!limpio) return "";
  if (/^(https?:|mailto:)/i.test(limpio)) return limpio;
  if (/^[a-z][a-z0-9+.-]*:/i.test(limpio)) return "";
  return "https://" + limpio;
}

function extensiones(placeholder) {
  return [
    StarterKit.configure({
      heading: false,
      blockquote: false,
      code: false,
      codeBlock: false,
      horizontalRule: false,
      strike: false,
      underline: false,
      trailingNode: false,
      link: {
        openOnClick: false,
        autolink: true,
        linkOnPaste: true,
        defaultProtocol: "https",
        isAllowedUri: (url) => Boolean(normalizarEnlace(url)),
      },
    }),
    Encabezado,
    Placeholder.configure({ placeholder: placeholder || "Escribe aquí." }),
  ];
}

// [etiqueta, título, acción, ¿activo?]
const BOTONES = [
  ["Encabezado 1", "Encabezado 1 (# al principio de la línea)",
    (e) => e.chain().focus().toggleHeading({ level: 2 }).run(), (e) => e.isActive("heading", { level: 2 })],
  ["Encabezado 2", "Encabezado 2 (## al principio de la línea)",
    (e) => e.chain().focus().toggleHeading({ level: 3 }).run(), (e) => e.isActive("heading", { level: 3 })],
  ["N", "Negrita (⌘B)", (e) => e.chain().focus().toggleBold().run(), (e) => e.isActive("bold")],
  ["C", "Cursiva (⌘I)", (e) => e.chain().focus().toggleItalic().run(), (e) => e.isActive("italic")],
  ["• Lista", "Lista con viñetas (- al principio de la línea)",
    (e) => e.chain().focus().toggleBulletList().run(), (e) => e.isActive("bulletList")],
  ["1. Lista", "Lista numerada (1. al principio de la línea)",
    (e) => e.chain().focus().toggleOrderedList().run(), (e) => e.isActive("orderedList")],
];

function boton(etiqueta, titulo) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "btn btn-xs btn-outline";
  b.textContent = etiqueta;
  b.title = titulo;
  b.setAttribute("aria-pressed", "false");
  // Sin esto, el clic quita el foco del editor y se pierde la selección.
  b.addEventListener("mousedown", (ev) => ev.preventDefault());
  return b;
}

function montarUno(caja) {
  const area = caja.querySelector("textarea");
  if (!area || caja.dataset.editorMontado) return;
  caja.dataset.editorMontado = "1";

  const barra = document.createElement("div");
  barra.className = "fa-et-barra";
  barra.setAttribute("role", "toolbar");
  barra.setAttribute("aria-label", "Formato del texto");

  const filaEnlace = document.createElement("div");
  filaEnlace.className = "fa-et-enlace";
  filaEnlace.hidden = true;
  // Texto y no `type="url"`: el campo está dentro del formulario, y una
  // dirección sin https:// lo dejaría inválido y, escondido, bloquearía el
  // envío sin decir nada (pasó en la prueba del 9-dic). La dirección la arregla
  // `normalizarEnlace`.
  const campoEnlace = document.createElement("input");
  campoEnlace.type = "text";
  campoEnlace.inputMode = "url";
  campoEnlace.autocomplete = "off";
  campoEnlace.placeholder = "https://…";
  campoEnlace.className = "input input-bordered input-xs";
  campoEnlace.setAttribute("aria-label", "Dirección del enlace");
  const ponerEnlace = boton("Poner el enlace", "Enlaza lo seleccionado, o escribe la dirección como enlace");
  ponerEnlace.className = "btn btn-xs btn-primary";
  const quitarEnlace = boton("Quitar el enlace", "Deja el texto sin enlace");
  quitarEnlace.className = "btn btn-xs btn-ghost";
  filaEnlace.append(campoEnlace, ponerEnlace, quitarEnlace);

  const lienzo = document.createElement("div");
  lienzo.className = "fa-et-lienzo fa-texto";

  area.required = false;
  area.removeAttribute("maxlength");
  area.hidden = true;
  caja.prepend(barra, filaEnlace, lienzo);

  const editor = new Editor({
    element: lienzo,
    extensions: extensiones(area.getAttribute("placeholder")),
    content: area.value,
    editorProps: {
      attributes: {
        "aria-label": area.getAttribute("aria-label") || "Texto",
        "aria-multiline": "true",
        role: "textbox",
      },
    },
  });

  const volcar = () => {
    area.value = editor.isEmpty ? "" : editor.getHTML();
  };

  const botones = BOTONES.map(([etiqueta, titulo, hacer, activo]) => {
    const b = boton(etiqueta, titulo);
    if (etiqueta === "N") b.style.fontWeight = "700";
    if (etiqueta === "C") b.style.fontStyle = "italic";
    b.addEventListener("click", () => hacer(editor));
    barra.append(b);
    return [b, activo];
  });
  const botonEnlace = boton("🔗 Enlace", "Enlace");
  barra.append(botonEnlace);

  const pintar = () => {
    for (const [b, activo] of botones) b.setAttribute("aria-pressed", String(activo(editor)));
    botonEnlace.setAttribute("aria-pressed", String(editor.isActive("link")));
  };

  const abrirEnlace = () => {
    filaEnlace.hidden = !filaEnlace.hidden;
    if (filaEnlace.hidden) return;
    campoEnlace.value = editor.getAttributes("link").href || "";
    campoEnlace.focus();
  };
  const poner = () => {
    const href = normalizarEnlace(campoEnlace.value);
    if (!href) {
      campoEnlace.classList.add("input-error");
      campoEnlace.title = "Escribe una dirección web (https://…)";
      campoEnlace.focus();
      return;
    }
    campoEnlace.classList.remove("input-error");
    campoEnlace.title = "";
    const cadena = editor.chain().focus();
    if (editor.state.selection.empty && !editor.isActive("link")) {
      // Sin nada seleccionado, la dirección misma es el texto del enlace.
      cadena.insertContent({ type: "text", text: href, marks: [{ type: "link", attrs: { href } }] }).run();
    } else {
      cadena.extendMarkRange("link").setLink({ href }).run();
    }
    campoEnlace.value = "";
    filaEnlace.hidden = true;
  };
  botonEnlace.addEventListener("click", abrirEnlace);
  ponerEnlace.addEventListener("click", poner);
  quitarEnlace.addEventListener("click", () => {
    editor.chain().focus().extendMarkRange("link").unsetLink().run();
    campoEnlace.value = "";
    filaEnlace.hidden = true;
  });
  campoEnlace.addEventListener("keydown", (ev) => {
    // Un Intro aquí mandaría el formulario entero.
    if (ev.key === "Enter") {
      ev.preventDefault();
      poner();
    } else if (ev.key === "Escape") {
      filaEnlace.hidden = true;
      editor.commands.focus();
    }
  });

  editor.on("update", volcar);
  editor.on("selectionUpdate", pintar);
  editor.on("transaction", pintar);
  volcar();
  pintar();
  caja.editor = editor;
}

export function montar(raiz) {
  (raiz || document).querySelectorAll("[data-editor-texto]").forEach(montarUno);
}

if (typeof window !== "undefined") {
  window.EditorTexto = { montar, normalizarEnlace };
}
