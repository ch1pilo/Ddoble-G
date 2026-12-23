// Comprobante: descargar PDF, descargar imagen y compartir (Web Share con el archivo; si no hay, descarga y abre WhatsApp).
// Usa html-to-image y jsPDF (CDN con versión fija) en el navegador; el servidor no genera archivos.
(function () {
  var hoja = document.getElementById('hoja-comprobante');
  if (!hoja) { return; }
  var archivo = hoja.getAttribute('data-archivo') || 'Comprobante';
  var telefono = hoja.getAttribute('data-whatsapp') || '';
  var texto = hoja.getAttribute('data-texto') || '';
  var mensaje = document.getElementById('comprobante-msg');
  var botones = document.querySelectorAll('#btn-pdf, #btn-imagen, #btn-compartir');

  function aviso(t) { if (mensaje) { mensaje.textContent = t || ''; } }
  function ocupado(si) { botones.forEach(function (b) { b.disabled = si; }); }
  async function listo() {
    if (!window.htmlToImage) { throw new Error('No se pudo cargar la librería de imágenes. Revise su conexión e intente de nuevo.'); }
    if (document.fonts && document.fonts.ready) { await document.fonts.ready; }
    var imgs = Array.prototype.slice.call(hoja.querySelectorAll('img'));
    await Promise.all(imgs.map(function (im) {
      if (im.decode) { return im.decode().catch(function () {}); }
      if (im.complete) { return Promise.resolve(); }
      return new Promise(function (ok) { im.onload = ok; im.onerror = ok; });
    }));
  }
  var opciones = { pixelRatio: 2, backgroundColor: '#ffffff', cacheBust: false };

  function descargar(url, nombre) {
    var a = document.createElement('a');
    a.href = url; a.download = nombre;
    document.body.appendChild(a); a.click(); a.remove();
  }
  function descargarBlob(blob, nombre) {
    var url = URL.createObjectURL(blob);
    descargar(url, nombre);
    setTimeout(function () { URL.revokeObjectURL(url); }, 5000);
  }

  var calentado = false;
  async function capturarPng() {
    await listo();
    // En Safari/WebKit (iPhone) la primera captura de foreignObject omite imágenes y tipografías recién cargadas:
    // una pasada previa fuerza al motor a decodificarlas dentro del SVG antes de tomar la imagen definitiva.
    if (!calentado) {
      await window.htmlToImage.toPng(hoja, opciones);
      await window.htmlToImage.toPng(hoja, opciones);
      calentado = true;
    }
    return await window.htmlToImage.toPng(hoja, opciones);
  }

  async function imagen() {
    var dataUrl = await capturarPng();
    var resp = await fetch(dataUrl);
    var blob = await resp.blob();
    if (!blob) { throw new Error('No se pudo generar la imagen.'); }
    return blob;
  }

  async function bajarImagen() {
    descargarBlob(await imagen(), archivo + '.png');
    aviso('Imagen descargada.');
  }

  async function bajarPdf() {
    if (!window.jspdf) { throw new Error('No se pudo cargar la librería de PDF. Revise su conexión e intente de nuevo.'); }
    var url = await capturarPng();
    var img = new Image();
    await new Promise(function (ok, mal) { img.onload = ok; img.onerror = mal; img.src = url; });
    var pdf = new window.jspdf.jsPDF({ unit: 'mm', format: 'a4' });
    var margen = 10, ancho = 210 - margen * 2, alto = ancho * img.height / img.width;
    if (alto > 297 - margen * 2) { alto = 297 - margen * 2; ancho = alto * img.width / img.height; }
    pdf.addImage(url, 'PNG', (210 - ancho) / 2, margen, ancho, alto);
    pdf.save(archivo + '.pdf');
    aviso('PDF descargado.');
  }

  async function compartir() {
    var blob = await imagen();
    var file = new File([blob], archivo + '.png', { type: 'image/png' });
    if (navigator.canShare && navigator.canShare({ files: [file] })) {
      try {
        await navigator.share({ files: [file], text: texto });
        aviso('');
        return;
      } catch (e) {
        if (e && e.name === 'AbortError') { return; }  // la persona cerró el menú de compartir
      }
    }
    descargarBlob(blob, archivo + '.png');
    aviso('Se descargó la imagen: adjúntela en el chat de WhatsApp que se abrió.');
    window.open('https://wa.me/' + telefono + '?text=' + encodeURIComponent(texto), '_blank', 'noopener');
  }

  function envolver(fn) {
    return async function () {
      ocupado(true); aviso('Preparando…');
      try { await fn(); } catch (e) { aviso((e && e.message) || 'No se pudo completar la acción.'); }
      ocupado(false);
    };
  }
  document.getElementById('btn-imagen').addEventListener('click', envolver(bajarImagen));
  document.getElementById('btn-pdf').addEventListener('click', envolver(bajarPdf));
  document.getElementById('btn-compartir').addEventListener('click', envolver(compartir));
})();
