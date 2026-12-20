// Cierra la hoja/panel de formulario (clientes) con el botón, tocando el fondo o con Escape.
(function () {
  function cerrar() {
    var hoja = document.getElementById('hoja');
    if (hoja) { hoja.innerHTML = ''; }
  }
  document.addEventListener('click', function (e) {
    if (e.target.closest('[data-cerrar-hoja]') || e.target.classList.contains('hoja-fondo')) { cerrar(); }
  });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') { cerrar(); } });
})();

// Paneles que se abren y cierran (data-toggle="id") y botón de motivo obligatorio.
(function () {
  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-toggle]');
    if (!b) { return; }
    var p = document.getElementById(b.getAttribute('data-toggle'));
    if (!p) { return; }
    var oculto = p.classList.toggle('oculto');
    b.setAttribute('aria-expanded', oculto ? 'false' : 'true');
  });
})();
