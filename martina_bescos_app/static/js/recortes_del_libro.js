/**
 * La página de un libro de recortes: miniaturas, vistazo en ventana e
 * interruptor de «sale a repasar» (fase 152).
 *
 * Todo sale de los `data-*` de cada fila (`li.fila-recorte`), que pone Django:
 * de qué PDF, qué páginas y qué rectángulo. Aquí no hay ni un dato propio.
 *
 * **Un solo dueño del estado.** El interruptor está en la fila y en la ventana
 * a la vez; los dos llaman a `fijar` y los dos se repintan desde
 * `data-encendido`, así que no pueden decir cosas distintas.
 *
 * **Miniaturas solo de lo que se ve**, como en `miniaturas.js`: un libro
 * troceado pasa de setenta recortes y bajarlos todos al abrir sería peor que
 * no tener miniaturas. No se reutiliza aquel fichero porque la ventana necesita
 * los mismos documentos ya bajados, y allí la caché es privada.
 */
(function () {
  'use strict';

  var WORKER = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js';
  var lista = document.getElementById('capitulos-del-libro');
  if (!lista || !window.pdfjsLib) return;

  var filas = Array.prototype.slice.call(lista.querySelectorAll('li.fila-recorte'));
  if (!filas.length) return;

  var documentos = {}; // url -> Promise del PDF

  function pdfDe(url) {
    if (!window.pdfjsLib.GlobalWorkerOptions.workerSrc) {
      window.pdfjsLib.GlobalWorkerOptions.workerSrc = WORKER;
    }
    if (!documentos[url]) {
      // Sin rangos: el servidor contesta el fichero entero a cada trozo.
      documentos[url] = window.pdfjsLib.getDocument({ url: url, disableRange: true }).promise;
      documentos[url].catch(function () { delete documentos[url]; });
    }
    return documentos[url];
  }

  function trozoDe(fila) {
    var l = (fila.dataset.rect || '').split(',').map(Number);
    if (l.length === 4 && l.every(function (n) { return !isNaN(n); })) {
      return { x: l[0], y: l[1], ancho: l[2] - l[0], alto: l[3] - l[1] };
    }
    return { x: 0, y: 0, ancho: 1, alto: 1 };
  }

  /** Pinta una página del recorte en `lienzo`, a `ancho` píxeles CSS. */
  function pintarPagina(fila, numero, lienzo, ancho) {
    var trozo = trozoDe(fila);
    return pdfDe(fila.dataset.pdf).then(function (pdf) {
      return pdf.getPage(Math.min(numero, pdf.numPages));
    }).then(function (pagina) {
      var densidad = Math.min(window.devicePixelRatio || 1, 2);
      var base = pagina.getViewport({ scale: 1 });
      var escala = (ancho * densidad) / (base.width * trozo.ancho);
      var vista = pagina.getViewport({ scale: escala });

      var entero = document.createElement('canvas');
      entero.width = Math.ceil(vista.width);
      entero.height = Math.ceil(vista.height);
      return pagina.render({
        canvasContext: entero.getContext('2d'),
        viewport: vista,
      }).promise.then(function () {
        lienzo.width = Math.ceil(entero.width * trozo.ancho);
        lienzo.height = Math.ceil(entero.height * trozo.alto);
        lienzo.getContext('2d').drawImage(
          entero,
          entero.width * trozo.x, entero.height * trozo.y,
          lienzo.width, lienzo.height,
          0, 0, lienzo.width, lienzo.height
        );
      });
    });
  }

  // --- Miniaturas -----------------------------------------------------------

  function miniatura(fila) {
    if (fila.dataset.pintada || !fila.dataset.pdf) return;
    fila.dataset.pintada = '1';
    var lienzo = fila.querySelector('.js-miniatura');
    var ancho = lienzo.parentElement.clientWidth || 144;
    pintarPagina(fila, parseInt(fila.dataset.desde, 10), lienzo, ancho).then(function () {
      lienzo.classList.remove('hidden');
    }).catch(function () {
      // Se queda el icono de debajo: es una miniatura, no un visor.
    });
  }

  if ('IntersectionObserver' in window) {
    var observador = new IntersectionObserver(function (entradas) {
      entradas.forEach(function (entrada) {
        if (!entrada.isIntersecting) return;
        observador.unobserve(entrada.target);
        miniatura(entrada.target);
      });
    }, { rootMargin: '300px' });
    filas.forEach(function (fila) { observador.observe(fila); });
  } else {
    filas.forEach(miniatura);
  }

  // --- Encender y apagar ----------------------------------------------------

  var recuento = document.getElementById('recuento-estudio');

  function repintar(fila) {
    var encendido = fila.dataset.encendido === '1';
    var casilla = fila.querySelector('.js-estudio');
    if (casilla) casilla.checked = encendido;
    fila.querySelectorAll('.js-atenuable').forEach(function (e) {
      e.classList.toggle('opacity-40', !encendido);
    });
    if (abierta === fila) repintarVentana();
  }

  function fijar(fila, quiero) {
    if (!fila.dataset.urlEstudio || fila.dataset.enviando) return;
    var antes = fila.dataset.encendido;
    fila.dataset.enviando = '1';
    // Se pinta ya y se corrige si el servidor dice otra cosa: repasar setenta
    // recortes esperando una ida y vuelta por cada uno se hace eterno.
    fila.dataset.encendido = quiero ? '1' : '0';
    repintar(fila);

    var cuerpo = new URLSearchParams();
    cuerpo.set('encendido', quiero ? '1' : '0');
    if (lista.dataset.para) cuerpo.set('para', lista.dataset.para);

    fetch(fila.dataset.urlEstudio, {
      method: 'POST',
      credentials: 'same-origin',
      headers: {
        'X-CSRFToken': lista.dataset.csrf,
        'Content-Type': 'application/x-www-form-urlencoded',
      },
      body: cuerpo.toString(),
    }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    }).then(function (datos) {
      fila.dataset.encendido = datos.encendido ? '1' : '0';
      var aviso = fila.querySelector('.js-por-el-grupo');
      if (aviso) aviso.classList.toggle('hidden', !datos.apagado_por_el_grupo);
      if (recuento) recuento.textContent = datos.encendidos;
    }).catch(function () {
      fila.dataset.encendido = antes;
      window.alert('No se ha podido guardar el cambio. Recarga la página y vuelve a probar.');
    }).then(function () {
      delete fila.dataset.enviando;
      repintar(fila);
    });
  }

  lista.addEventListener('change', function (e) {
    if (!e.target.classList.contains('js-estudio')) return;
    fijar(e.target.closest('li.fila-recorte'), e.target.checked);
  });

  // --- La ventana del vistazo -----------------------------------------------

  var ventana = document.getElementById('vistazo-recorte');
  var cuerpo = document.getElementById('vistazo-cuerpo');
  var interruptor = document.getElementById('vistazo-interruptor');
  var estado = document.getElementById('vistazo-estado');
  var abierta = null;
  var tanda = 0; // para tirar lo que llegue tarde de un recorte ya pasado

  function repintarVentana() {
    if (!abierta || !interruptor) return;
    var encendido = abierta.dataset.encendido === '1';
    interruptor.checked = encendido;
    estado.textContent = encendido ? 'Sale a repasar' : 'Apagado';
    estado.classList.toggle('opacity-50', !encendido);
  }

  function abrir(fila) {
    abierta = fila;
    var mia = ++tanda;
    var n = filas.indexOf(fila);
    document.getElementById('vistazo-titulo').textContent = fila.dataset.titulo;
    document.getElementById('vistazo-detalle').textContent =
      fila.dataset.detalle + ' · ' + (n + 1) + ' de ' + filas.length;
    document.getElementById('vistazo-abrir').href = fila.dataset.visor;
    document.getElementById('vistazo-anterior').disabled = n === 0;
    document.getElementById('vistazo-siguiente').disabled = n === filas.length - 1;
    repintarVentana();

    cuerpo.textContent = '';
    cuerpo.scrollTop = 0;
    if (!ventana.open) ventana.showModal();

    var desde = parseInt(fila.dataset.desde, 10);
    var hasta = parseInt(fila.dataset.hasta, 10);
    var ancho = Math.min(cuerpo.clientWidth - 16, 1100);

    // De una en una y en orden: la primera página es la que decide casi
    // siempre, y pintarlas todas a la vez la retrasa.
    function siguiente(numero) {
      if (numero > hasta || mia !== tanda) return;
      var lienzo = document.createElement('canvas');
      lienzo.className = 'bg-white shadow max-w-full h-auto';
      lienzo.style.width = ancho + 'px';
      pintarPagina(fila, numero, lienzo, ancho).then(function () {
        if (mia !== tanda) return;
        cuerpo.appendChild(lienzo);
        siguiente(numero + 1);
      }).catch(function () {
        if (mia !== tanda || numero !== desde) return;
        cuerpo.textContent = 'No se ha podido abrir este recorte.';
      });
    }
    siguiente(desde);

    // Que la fila acompañe: al cerrar, se está donde se estaba mirando.
    fila.scrollIntoView({ block: 'nearest' });
  }

  function mover(pasos) {
    if (!abierta) return;
    var destino = filas[filas.indexOf(abierta) + pasos];
    if (destino) abrir(destino);
  }

  lista.addEventListener('click', function (e) {
    var boton = e.target.closest('.js-vistazo');
    if (boton) abrir(boton.closest('li.fila-recorte'));
  });
  document.getElementById('vistazo-anterior').addEventListener('click', function () { mover(-1); });
  document.getElementById('vistazo-siguiente').addEventListener('click', function () { mover(1); });
  if (interruptor) {
    interruptor.addEventListener('change', function () {
      if (abierta) fijar(abierta, interruptor.checked);
    });
  }
  ventana.addEventListener('close', function () { abierta = null; tanda++; });

  // Con el teclado se repasa un libro entero sin tocar el ratón: flechas para
  // pasar, espacio para encender o apagar, Escape (nativo) para salir.
  //
  // Se escucha en el documento y no en la ventana: tras tocar el recorte el
  // foco se queda en el `body`, y entonces las teclas no pasan por ella.
  document.addEventListener('keydown', function (e) {
    if (!ventana.open) return;
    if (e.key === 'ArrowRight') { e.preventDefault(); mover(1); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); mover(-1); }
    else if (e.key === ' ' && interruptor) {
      e.preventDefault();
      if (abierta) fijar(abierta, abierta.dataset.encendido !== '1');
    }
  });
  // Una casilla con el foco se activa al SOLTAR el espacio, no al pulsarlo:
  // sin esto, el espacio encendería y apagaría en el mismo gesto.
  document.addEventListener('keyup', function (e) {
    if (ventana.open && e.key === ' ') e.preventDefault();
  });
})();
