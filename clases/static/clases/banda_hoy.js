/* La banda de hoy (fase 92): el panel de la tecla B en la clase.
 *
 * Pinta lo que devuelve `clases:banda_hoy`: quién toca cada puesto, quién le
 * ayuda y, si falta un titular, a quién poner. Un toque acepta el sustituto
 * propuesto. Toda regla vive en `clases/banda.py`; aquí solo se pinta y se envía.
 *
 * Desde la fase 122 la banda va por canciones: el turno es el de la canción
 * que está en pantalla, así que el panel pregunta siempre con ese elemento.
 *
 * Debajo (fase 117), los que hoy no tienen puesto, en tres columnas: ukelele,
 * xilófono y coros. Cada uno sale en lo que prefiere; tocar un nombre y luego
 * otra columna lo cambia para la canción que está en pantalla.
 *
 * Desde la fase 126 ese mismo nombre también puede ir a un puesto de la banda:
 * con alguien elegido, las filas son destino. Una plaza vacía que se cubre
 * desde aquí queda en la banda de la canción (`en_la_cancion`); una plaza
 * con titular se cubre solo para hoy, como siempre.
 */
(function () {
  var panel = document.getElementById('panel-banda');
  if (!panel) return;
  var cuerpo = panel.querySelector('#banda-tabla tbody');
  var eleccion = document.getElementById('banda-elegir');
  var datos = null;
  var elegido = null; // el alumno de «Los demás» que se está moviendo de columna
  var datosDeLaEleccion = null; // con qué datos se abrió «¿Quién toca…?»

  // El elemento que está en pantalla: de él sale la canción. `playlist` y
  // `currentIndex` son de present.html.
  function itemActual() {
    var lista = window.playlist || [];
    var item = lista[window.currentIndex];
    return item && item.pk ? item.pk : null;
  }

  function el(tag, clase, texto) {
    var e = document.createElement(tag);
    if (clase) e.className = clase;
    if (texto !== undefined && texto !== null) e.textContent = texto;
    return e;
  }

  function boton(texto, clase, alPulsar) {
    var b = el('button', clase, texto);
    b.type = 'button';
    b.addEventListener('click', function (ev) { ev.stopPropagation(); alPulsar(); });
    return b;
  }

  function aviso(texto, enlace) {
    var a = document.getElementById('banda-aviso');
    a.textContent = texto || '';
    if (enlace) {
      a.appendChild(document.createTextNode(' '));
      var l = el('a', '', enlace.texto);
      l.href = enlace.url;
      l.target = '_blank';
      a.appendChild(l);
    }
    a.hidden = !texto;
  }

  window.bandaAbierta = function () { return panel.classList.contains('abierto'); };

  window.abrirBanda = function () {
    panel.classList.add('abierto');
    traer();
  };

  window.cerrarBanda = function () {
    cerrarEleccion();
    elegido = null;
    panel.classList.remove('abierto');
  };

  function traer() {
    var item = itemActual();
    fetch(panel.dataset.url + (item ? '?item=' + item : ''), { credentials: 'same-origin' })
      .then(function (r) { return r.json(); })
      .then(pintar)
      .catch(function () { aviso('No he podido traer la banda.'); });
  }

  // `enLaCancion`: la plaza se escribe en la banda de la canción, no solo hoy.
  function enviar(plaza, alumno, enLaCancion) {
    cerrarEleccion();
    elegido = null;
    fetch(panel.dataset.cambio, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': panel.dataset.csrf },
      body: JSON.stringify({ plaza: plaza, alumno: alumno, item: itemActual(), en_la_cancion: !!enLaCancion }),
    })
      .then(function (r) { return r.json().then(function (c) { return { ok: r.ok, c: c }; }); })
      .then(function (res) {
        if (!res.ok) { aviso((res.c.errores || ['No se ha guardado.']).join(' ')); return; }
        pintar(res.c);
      })
      .catch(function () { aviso('Sin conexión: el cambio no se ha guardado.'); });
  }

  function cerrarEleccion() { eleccion.hidden = true; eleccion.innerHTML = ''; }

  // Si hoy se ve la tabla de la banda (hay canción con turno).
  function hayTabla() { return !!(datos && datos.hay_banda && !datos.sin_turno); }

  // El nombre del alumno de «Los demás» que se está moviendo, o ''.
  function nombreDelElegido() {
    var r = datos && datos.resto;
    var nombre = '';
    if (r && elegido !== null) {
      r.columnas.forEach(function (c) {
        c.alumnos.forEach(function (a) { if (a.id === elegido) nombre = a.nombre; });
      });
    }
    return nombre;
  }

  function enviarResto(alumno, papel) {
    elegido = null;
    fetch(panel.dataset.resto, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': panel.dataset.csrf },
      body: JSON.stringify({ item: datos.resto.item, alumno: alumno, papel: papel }),
    })
      .then(function (r) { return r.json().then(function (c) { return { ok: r.ok, c: c }; }); })
      .then(function (res) {
        if (!res.ok) { aviso((res.c.errores || ['No se ha guardado.']).join(' ')); pintarResto(); return; }
        pintar(res.c);
      })
      .catch(function () { aviso('Sin conexión: el cambio no se ha guardado.'); pintarResto(); });
  }

  // Los que no tienen puesto hoy. Dos toques: el nombre y la columna a la que va.
  function pintarResto() {
    var caja = document.getElementById('banda-resto');
    var columnas = document.getElementById('banda-columnas');
    var pista = document.getElementById('banda-resto-pista');
    var volver = document.getElementById('banda-resto-reset');
    var r = datos && datos.resto;
    var cuantos = r ? r.columnas.reduce(function (n, c) { return n + c.alumnos.length; }, 0) : 0;
    columnas.innerHTML = '';
    if (!r || !cuantos) { caja.hidden = true; return; }
    caja.hidden = false;
    var seApunta = r.item !== null;
    var nombreElegido = nombreDelElegido();
    if (!nombreElegido) elegido = null;
    document.getElementById('banda-cancion').textContent = r.cancion ? 'en «' + r.cancion + '»' : '';
    volver.hidden = !r.cambiados;
    volver.onclick = function () { enviarResto(null, null); };
    pista.classList.toggle('activa', !!nombreElegido);
    pista.textContent = !seApunta ? 'Así lo prefieren. Abre una canción para apuntar su reparto.'
      : nombreElegido ? '¿A dónde va ' + nombreElegido + '? Toca ' + (hayTabla() ? 'un puesto de la banda o una columna.' : 'una columna.')
      : 'Toca un nombre y después ' + (hayTabla() ? 'el puesto o la columna' : 'la columna') + ' a la que va. Queda guardado para esta canción.';

    r.columnas.forEach(function (c) {
      var esSuya = c.alumnos.some(function (a) { return a.id === elegido; });
      var destino = elegido !== null && !esSuya;
      var col = el('div', 'columna' + (destino ? ' destino' : ''));
      var titulo = el('h3', '', c.icono + ' ' + c.nombre);
      titulo.appendChild(el('small', '', String(c.alumnos.length)));
      col.appendChild(titulo);
      var nombres = el('div', 'nombres');
      if (!c.alumnos.length) nombres.appendChild(el('span', 'nadie', 'Nadie'));
      c.alumnos.forEach(function (a) {
        var clase = 'nombre' + (a.cambiado ? ' cambiado' : '') + (a.id === elegido ? ' elegido' : '');
        var b = boton(a.nombre, clase, function () {
          if (destino) { enviarResto(elegido, c.papel); return; }
          elegido = a.id === elegido ? null : a.id;
          pintar(datos); // también la tabla: sus filas pasan a ser destino
        });
        b.disabled = !seApunta;
        if (a.cambiado) b.title = 'Solo en esta canción: suele preferir ' + (a.prefiere === 'xilofono' ? 'xilófono' : a.prefiere);
        nombres.appendChild(b);
      });
      col.appendChild(nombres);
      col.appendChild(el('div', 'aqui', 'Pasar aquí a ' + nombreElegido));
      if (destino) col.addEventListener('click', function () { enviarResto(elegido, c.papel); });
      columnas.appendChild(col);
    });
  }

  function elegir(fila) {
    datosDeLaEleccion = datos;
    // Una plaza sin titular se llena en la banda de la canción; con titular, solo hoy.
    var vacia = !fila.titular;
    eleccion.innerHTML = '';
    eleccion.appendChild(el('div', 'pregunta', vacia
      ? '¿Quién toca ' + fila.etiqueta + ' en «' + datos.cancion + '»? Se queda en la banda de la canción.'
      : '¿Quién toca hoy ' + fila.etiqueta + '?'));
    var lista = el('div', 'opciones');
    if (!datos.libres.length) lista.appendChild(el('span', 'nadie', 'No queda nadie presente sin puesto.'));
    datos.libres.forEach(function (a) {
      var texto = a.nombre + ' (' + a.turnos + ')' + (a.fuera ? ' · no entra en la banda' : '');
      lista.appendChild(boton(texto, 'opcion', function () { enviar(fila.plaza, a.id, vacia); }));
    });
    eleccion.appendChild(lista);
    eleccion.appendChild(boton('Cancelar', 'cancelar', cerrarEleccion));
    if (!vacia) {
      eleccion.appendChild(boton('Dejar ' + fila.etiqueta + ' vacía en la canción', 'cancelar', function () {
        enviar(fila.plaza, null, true);
      }));
    }
    eleccion.hidden = false;
  }

  function pintar(d) {
    datos = d;
    // Un «¿Quién toca…?» abierto lleva la lista de antes: con datos nuevos, se cierra.
    if (d !== datosDeLaEleccion) cerrarEleccion();
    document.getElementById('banda-rejilla').href = d.url_rejilla;
    cuerpo.innerHTML = '';
    var tabla = document.getElementById('banda-tabla');
    pintarResto();
    if (!d.hay_banda) {
      tabla.hidden = true;
      document.getElementById('banda-turno').textContent = '';
      aviso('Este grupo aún no tiene banda.', { texto: 'Prepárala en la rejilla del curso', url: d.url_rejilla });
      return;
    }
    document.getElementById('banda-titulo').textContent = d.cancion && !d.sin_turno ? '🎸 La banda de «' + d.cancion + '»' : '🎸 La banda';
    document.getElementById('banda-turno').textContent = d.turno ? 'Turno ' + d.turno + ' de ' + d.total_turnos : '';
    if (d.sin_turno) {
      tabla.hidden = true;
      if (d.cancion) {
        aviso('«' + d.cancion + '» no tiene turno de banda.', { texto: 'Dale uno en la rejilla', url: d.url_rejilla });
      } else {
        aviso('En pantalla no hay ninguna canción: la banda va por canciones. Pasa a la letra, la partitura o el vídeo de una.');
      }
      return;
    }
    aviso('');
    tabla.hidden = false;
    document.getElementById('banda-col3').textContent = 'Le ayuda si se atasca';
    var nombreElegido = nombreDelElegido();

    d.filas.forEach(function (f) {
      var tr = el('tr', f.falta ? 'falta' : '');
      if (nombreElegido) {
        // El alumno elegido en «Los demás» va a este puesto con un toque.
        var alumnoElegido = elegido;
        tr.classList.add('destino');
        tr.addEventListener('click', function () { enviar(f.plaza, alumnoElegido, !f.titular); });
      }
      tr.appendChild(el('td', 'puesto', f.icono + ' ' + f.etiqueta));

      var hoy = el('td', 'hoy');
      if (f.cambio) {
        hoy.appendChild(el('b', '', f.cambio_nombre));
        var motivo = f.falta ? ', sustituye a ' + f.titular_nombre + ', que falta'
          : (f.titular ? ', en lugar de ' + f.titular_nombre : '');
        hoy.appendChild(document.createTextNode(motivo + ' '));
        hoy.appendChild(boton('Deshacer', 'deshacer', function () { enviar(f.plaza, null); }));
      } else if (f.falta || !f.titular) {
        // Tachado, solo el nombre: «falta» se tiene que leer desde el fondo.
        function quien() {
          if (f.titular) {
            hoy.appendChild(el('span', 'ausente', f.titular_nombre));
            hoy.appendChild(document.createTextNode(' falta'));
          } else {
            hoy.appendChild(el('span', 'vacia', 'Plaza vacía'));
          }
        }
        if (f.lo_cubre_el_profesor) {
          quien();
          hoy.appendChild(document.createTextNode(' · lo cubres tú'));
          hoy.appendChild(boton('elegir…', 'otro', function () { elegir(f); }));
        } else if (f.propuesto) {
          quien();
          hoy.appendChild(document.createTextNode(' → '));
          hoy.appendChild(boton('Que toque ' + f.propuesto_nombre + ' ✓', 'aceptar', function () { enviar(f.plaza, f.propuesto, !f.titular); }));
          hoy.appendChild(boton('otro…', 'otro', function () { elegir(f); }));
        } else {
          quien();
          hoy.appendChild(document.createTextNode(' · no queda nadie libre'));
        }
      } else {
        hoy.appendChild(el('b', '', f.titular_nombre));
        hoy.appendChild(document.createTextNode(' '));
        hoy.appendChild(boton('cambiar', 'otro discreto', function () { elegir(f); }));
      }
      if (nombreElegido) hoy.appendChild(el('span', 'aqui', '← ' + nombreElegido + ' aquí'));
      tr.appendChild(hoy);

      var tercera = f.ayuda_nombre ? f.ayuda_nombre + (f.ayuda_falta ? ' (falta)' : '') : '';
      tr.appendChild(el('td', 'ayuda', tercera || '—'));
      cuerpo.appendChild(tr);
    });
  }
})();
