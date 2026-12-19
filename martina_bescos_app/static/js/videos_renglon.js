// Vídeos de renglón de la letra con acordes (fase 151).
//
// «Así hago yo esta parte»: un vídeo corto colgado de un renglón, con una
// etiqueta («Guitarra 1», «Guitarra 2»). El desplegable de la barra elige de
// qué etiqueta se ven, y «Repasar» los pone seguidos.
//
// No toca `chordpro.js`: la letra se pinta como siempre y esto la decora
// después, cada vez (transportar repinta la letra entera y se lleva las marcas).
//
// El renglón de un vídeo se busca por su TEXTO y por cuál de sus repeticiones
// es, no por su número: corregir la letra mueve los números. El número queda
// de respaldo (renglones sin letra, o un texto que ya no está).
(function () {
  "use strict";

  var CLAVE_FILTRO = "cpv-filtro";
  var CLAVE_ETIQUETA = "cpv-mi-etiqueta";
  var NO = "", TODAS = "*";

  var cfg = null;
  var datos = { videos: [], etiquetas: [], puede_subir: false };
  var filtro = null;
  var sondeo = null;
  var modal = null;

  function crear(etiqueta, clase, texto) {
    var el = document.createElement(etiqueta);
    if (clase) el.className = clase;
    if (texto != null) el.textContent = texto;
    return el;
  }

  function guardado(clave) {
    try { return window.localStorage.getItem(clave); } catch (e) { return null; }
  }
  function guardar(clave, valor) {
    try { window.localStorage.setItem(clave, valor); } catch (e) { /* modo privado */ }
  }

  // ── Renglones ──

  function normalizar(texto) {
    return (texto || "").replace(/\s+/g, " ").trim().toLowerCase().slice(0, 300);
  }

  // Cada renglón de la hoja con su ancla: texto, cuál de sus repeticiones e índice.
  function renglones() {
    var vistos = {};
    return Array.prototype.map.call(cfg.salida.querySelectorAll(".row"), function (fila, indice) {
      var texto = normalizar(Array.prototype.map.call(
        fila.querySelectorAll(".lyrics"), function (l) { return l.textContent; }
      ).join(""));
      var ocurrencia = vistos[texto] || 0;
      vistos[texto] = ocurrencia + 1;
      var visto = Array.prototype.map.call(
        fila.querySelectorAll(".lyrics"), function (l) { return l.textContent; }
      ).join("").replace(/\s+/g, " ").trim();
      return { fila: fila, texto: texto, visto: visto, ocurrencia: ocurrencia, indice: indice };
    });
  }

  function renglonDe(video, lista) {
    if (!lista.length) return null;
    if (video.texto) {
      var iguales = lista.filter(function (r) { return r.texto === video.texto; });
      if (iguales.length) return iguales[Math.min(video.ocurrencia, iguales.length - 1)];
    }
    return lista[Math.min(video.indice, lista.length - 1)];
  }

  // ── Filtro ──

  function visibles() {
    if (filtro === NO) return [];
    return datos.videos.filter(function (v) { return filtro === TODAS || v.etiqueta === filtro; });
  }

  // En el orden de la hoja, que es el orden en que se repasan.
  function enOrden() {
    var lista = renglones();
    return visibles()
      .map(function (v) { var r = renglonDe(v, lista); return { v: v, i: r ? r.indice : 0 }; })
      .sort(function (a, b) { return a.i - b.i || a.v.id - b.v.id; })
      .map(function (x) { return x.v; });
  }

  function pintarSelector() {
    var sel = cfg.selector;
    var hay = datos.videos.length > 0;
    sel.hidden = !hay && !datos.puede_subir;
    sel.innerHTML = "";
    var opciones = [[NO, "🎬 Vídeos: no"], [TODAS, "🎬 Todos los vídeos" + (hay ? " (" + datos.videos.length + ")" : "")]];
    var cuenta = {};
    datos.videos.forEach(function (v) { cuenta[v.etiqueta] = (cuenta[v.etiqueta] || 0) + 1; });
    Object.keys(cuenta).sort().forEach(function (e) { opciones.push([e, "🎬 " + e + " (" + cuenta[e] + ")"]); });
    opciones.forEach(function (o) {
      var op = crear("option", null, o[1]);
      op.value = o[0];
      sel.appendChild(op);
    });
    if (filtro !== NO && filtro !== TODAS && !cuenta[filtro]) filtro = hay ? TODAS : NO;
    sel.value = filtro;
    cfg.repasar.hidden = visibles().length === 0;
  }

  // ── Marcas en la hoja ──

  function pintar() {
    if (!cfg) return;
    Array.prototype.forEach.call(cfg.salida.querySelectorAll(".cpv"), function (el) { el.remove(); });
    cfg.salida.classList.toggle("cpv-activo", filtro !== NO);
    if (filtro === NO) return;
    var lista = renglones();
    var porFila = {};
    visibles().forEach(function (v) {
      var r = renglonDe(v, lista);
      if (r) (porFila[r.indice] = porFila[r.indice] || []).push(v);
    });
    lista.forEach(function (r) {
      var suyos = porFila[r.indice] || [];
      if (!suyos.length && !datos.puede_subir) return;
      var caja = crear("span", "cpv");
      suyos.forEach(function (v) {
        var chip = crear("button", "cpv-chip", "▶ " + v.etiqueta + (v.estado === "listo" ? "" : " ⏳"));
        chip.type = "button";
        chip.title = (v.nota ? v.nota + " · " : "") + (v.autor || "");
        chip.addEventListener("click", function () { abrirVisor(v.id); });
        caja.appendChild(chip);
      });
      if (datos.puede_subir) {
        var mas = crear("button", "cpv-mas", "＋");
        mas.type = "button";
        mas.title = "Añadir un vídeo a este renglón";
        mas.setAttribute("aria-label", mas.title);
        mas.addEventListener("click", function () { abrirSubida(r); });
        caja.appendChild(mas);
      }
      r.fila.appendChild(caja);
    });
  }

  // ── Datos ──

  function cargar() {
    return fetch(cfg.urlLista, { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d) return;
        datos = d;
        if (filtro === null) {
          var previo = guardado(CLAVE_FILTRO);
          filtro = previo !== null ? previo : (d.videos.length ? TODAS : NO);
        }
        pintarSelector();
        pintar();
        vigilar();
      });
  }

  // Mientras alguno se esté comprimiendo, se vuelve a preguntar cada 20 s.
  function vigilar() {
    clearTimeout(sondeo);
    var pendientes = datos.videos.some(function (v) { return v.estado === "pendiente" || v.estado === "procesando"; });
    if (pendientes) sondeo = setTimeout(cargar, 20000);
  }

  function enviar(url, cuerpo) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": cfg.csrf, "Content-Type": "application/json" },
      body: JSON.stringify(cuerpo || {}),
    }).then(function (r) { return r.json().then(function (d) { return { ok: r.ok, datos: d }; }); });
  }

  // ── Ventana ──

  function abrirModal(titulo) {
    cerrarModal();
    modal = crear("div", "cpv-fondo");
    var caja = crear("div", "cpv-caja");
    var cabecera = crear("div", "cpv-cabecera");
    cabecera.appendChild(crear("strong", null, titulo));
    var x = crear("button", "btn btn-sm btn-ghost", "✕");
    x.type = "button";
    x.setAttribute("aria-label", "Cerrar");
    x.addEventListener("click", cerrarModal);
    cabecera.appendChild(x);
    caja.appendChild(cabecera);
    modal.appendChild(caja);
    modal.addEventListener("click", function (e) { if (e.target === modal) cerrarModal(); });
    document.addEventListener("keydown", teclas, true);
    document.body.appendChild(modal);
    return caja;
  }

  function cerrarModal() {
    if (!modal) return;
    document.removeEventListener("keydown", teclas, true);
    modal.remove();
    modal = null;
  }

  function teclas(e) {
    if (e.key === "Escape") { e.stopPropagation(); cerrarModal(); }
  }

  // ── Subir ──

  function campo(caja, rotulo, entrada) {
    var l = crear("label", "cpv-campo");
    l.appendChild(crear("span", null, rotulo));
    l.appendChild(entrada);
    caja.appendChild(l);
    return entrada;
  }

  function abrirSubida(renglon) {
    var caja = abrirModal("Añadir un vídeo a este renglón");
    caja.appendChild(crear("p", "cpv-renglon", renglon.visto ? "«" + renglon.visto.slice(0, 90) + "»" : "Renglón sin letra"));

    var etiqueta = crear("input", "input input-bordered input-sm");
    etiqueta.setAttribute("list", "cpv-etiquetas");
    etiqueta.maxLength = 40;
    etiqueta.placeholder = "Guitarra 1";
    etiqueta.value = guardado(CLAVE_ETIQUETA) || "";
    var sugerencias = crear("datalist");
    sugerencias.id = "cpv-etiquetas";
    datos.etiquetas.forEach(function (e) { var o = crear("option"); o.value = e; sugerencias.appendChild(o); });
    caja.appendChild(sugerencias);
    campo(caja, "Quién o qué parte", etiqueta);

    var nota = crear("input", "input input-bordered input-sm");
    nota.maxLength = 200;
    nota.placeholder = "Opcional: arpegio con cejilla en el 5";
    campo(caja, "Nota", nota);

    var archivo = crear("input", "file-input file-input-bordered file-input-sm");
    archivo.type = "file";
    archivo.accept = "video/*";
    campo(caja, "Vídeo (grábalo o elígelo)", archivo);

    var enlace = crear("input", "input input-bordered input-sm");
    enlace.type = "url";
    enlace.placeholder = "https://youtu.be/…";
    campo(caja, "…o un enlace de YouTube", enlace);

    var aviso = crear("p", "cpv-aviso");
    caja.appendChild(aviso);
    var pie = crear("div", "cpv-pie");
    var subir = crear("button", "btn btn-sm btn-primary", "Subir");
    subir.type = "button";
    pie.appendChild(subir);
    caja.appendChild(pie);

    subir.addEventListener("click", function () {
      var marca = etiqueta.value.replace(/\s+/g, " ").trim();
      if (!marca) { aviso.textContent = "Pon la etiqueta: Guitarra 1, Guitarra 2…"; return; }
      if (!archivo.files[0] && !enlace.value.trim()) { aviso.textContent = "Falta el vídeo o el enlace."; return; }
      var cuerpo = new FormData();
      cuerpo.append("etiqueta", marca);
      cuerpo.append("nota", nota.value);
      cuerpo.append("texto", renglon.texto);
      cuerpo.append("ocurrencia", renglon.ocurrencia);
      cuerpo.append("indice", renglon.indice);
      if (archivo.files[0]) cuerpo.append("archivo", archivo.files[0]);
      else cuerpo.append("enlace", enlace.value.trim());

      subir.disabled = true;
      var xhr = new XMLHttpRequest();
      xhr.open("POST", cfg.urlSubir);
      xhr.setRequestHeader("X-CSRFToken", cfg.csrf);
      xhr.upload.addEventListener("progress", function (e) {
        if (e.lengthComputable) aviso.textContent = "Subiendo… " + Math.round(100 * e.loaded / e.total) + " %";
      });
      xhr.addEventListener("load", function () {
        var respuesta = {};
        try { respuesta = JSON.parse(xhr.responseText); } catch (e) { /* no era JSON */ }
        if (xhr.status === 201) {
          guardar(CLAVE_ETIQUETA, marca);
          if (filtro === NO) { filtro = TODAS; guardar(CLAVE_FILTRO, filtro); }
          cerrarModal();
          cargar();
          return;
        }
        subir.disabled = false;
        aviso.textContent = respuesta.error || (xhr.status === 413 ? "El vídeo es demasiado grande." : "No se ha podido subir (" + xhr.status + ").");
      });
      xhr.addEventListener("error", function () {
        subir.disabled = false;
        aviso.textContent = "Se ha cortado la conexión. Prueba otra vez.";
      });
      aviso.textContent = "Subiendo…";
      xhr.send(cuerpo);
    });
    etiqueta.focus();
  }

  // ── Ver y repasar ──

  function abrirVisor(id) {
    var lista = enOrden();
    var pos = Math.max(0, lista.map(function (v) { return v.id; }).indexOf(id));
    var v = lista[pos];
    if (!v) return;
    var caja = abrirModal(v.etiqueta + (lista.length > 1 ? " · " + (pos + 1) + " de " + lista.length : ""));

    var r = renglonDe(v, renglones());
    if (r) r.fila.scrollIntoView({ block: "center" });
    var linea = [v.nota, v.autor].filter(Boolean).join(" · ");
    if (linea) caja.appendChild(crear("p", "cpv-renglon", linea));

    var marco = crear("div", "cpv-marco");
    var siguiente = function () { if (pos + 1 < lista.length) abrirVisor(lista[pos + 1].id); };
    if (v.youtube) {
      var yt = crear("iframe");
      yt.src = "https://www.youtube-nocookie.com/embed/" + v.youtube + "?rel=0";
      yt.allow = "accelerometer; encrypted-media; gyroscope; picture-in-picture; fullscreen";
      yt.setAttribute("allowfullscreen", "");
      marco.appendChild(yt);
    } else {
      var video = crear("video");
      video.controls = true;
      video.playsInline = true;
      video.preload = "metadata";
      video.src = v.ver;
      video.addEventListener("ended", siguiente);
      marco.appendChild(video);
      video.play().catch(function () { /* sin gesto del usuario no arranca solo */ });
    }
    caja.appendChild(marco);
    if (!v.youtube && v.estado !== "listo") {
      caja.appendChild(crear("p", "cpv-aviso", v.estado === "fallido"
        ? "No se pudo comprimir: se ve el vídeo tal como se subió."
        : "Se está comprimiendo: de momento se ve tal como se subió."));
    }

    var pie = crear("div", "cpv-pie");
    var antes = crear("button", "btn btn-sm", "‹ Anterior");
    antes.type = "button";
    antes.disabled = pos === 0;
    antes.addEventListener("click", function () { abrirVisor(lista[pos - 1].id); });
    var despues = crear("button", "btn btn-sm", "Siguiente ›");
    despues.type = "button";
    despues.disabled = pos + 1 >= lista.length;
    despues.addEventListener("click", siguiente);
    pie.appendChild(antes);
    pie.appendChild(despues);
    if (v.puede_borrar) {
      // Sin ventana de confirmación del navegador: el botón pide el segundo toque.
      var borrar = crear("button", "btn btn-sm btn-ghost cpv-borrar", "Borrar");
      borrar.type = "button";
      var armado = false;
      borrar.addEventListener("click", function () {
        if (!armado) { armado = true; borrar.textContent = "¿Borrarlo? Toca otra vez"; return; }
        borrar.disabled = true;
        enviar(v.borrar).then(function () { cerrarModal(); cargar(); });
      });
      pie.appendChild(borrar);
    }
    caja.appendChild(pie);
  }

  // ── Arranque ──

  function iniciar(opciones) {
    cfg = opciones;
    cfg.selector.addEventListener("change", function () {
      filtro = cfg.selector.value;
      guardar(CLAVE_FILTRO, filtro);
      cfg.repasar.hidden = visibles().length === 0;
      pintar();
    });
    cfg.repasar.addEventListener("click", function () {
      var lista = enOrden();
      if (lista.length) abrirVisor(lista[0].id);
    });
    return cargar();
  }

  window.VideosDeRenglon = { iniciar: iniciar, pintar: pintar, recargar: cargar };
})();
