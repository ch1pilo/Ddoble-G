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

// Nuevo cliente desde Nueva factura: al crearse, se cierra el modal y la factura lo elige (sin recargar). Foco al abrir.
(function () {
  document.body.addEventListener('cliente-creado', function (e) {
    var hoja = document.getElementById('hoja');
    if (hoja) { hoja.innerHTML = ''; }
    var form = document.getElementById('form-factura');
    if (form && window.htmx) {
      window.htmx.ajax('POST', form.getAttribute('data-elegir-cliente'), { source: form, target: '#cliente-elegido', swap: 'innerHTML', values: { cliente: e.detail.id } });
    }
  });
  document.body.addEventListener('htmx:afterSwap', function (e) {
    if (e.target && e.target.id === 'hoja') {
      var campo = e.target.querySelector('input:not([type=hidden]), select');
      if (campo) { campo.focus(); }
    }
  });
})();
