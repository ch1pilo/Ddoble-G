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
