/* Interacciones de demostración (sin backend). */
(function () {
  // Abrir / cerrar paneles: <button data-toggle="id">
  document.querySelectorAll('[data-toggle]').forEach(function (b) {
    b.addEventListener('click', function () {
      var p = document.getElementById(b.getAttribute('data-toggle'));
      if (!p) return;
      var oculto = p.classList.toggle('oculto');
      b.setAttribute('aria-expanded', oculto ? 'false' : 'true');
    });
  });

  // Segmentos y chips: un solo activo por grupo (data-grupo)
  document.querySelectorAll('.segmento, .chips').forEach(function (g) {
    g.addEventListener('click', function (e) {
      var b = e.target.closest('button');
      if (!b || !g.contains(b)) return;
      g.querySelectorAll('button').forEach(function (x) { x.classList.remove('activo'); x.setAttribute('aria-pressed', 'false'); });
      b.classList.add('activo'); b.setAttribute('aria-pressed', 'true');
      var m = b.getAttribute('data-moneda');
      if (m) {
        document.querySelectorAll('[data-solo]').forEach(function (el) {
          el.classList.toggle('oculto', el.getAttribute('data-solo') !== m);
        });
        document.querySelectorAll('[data-simbolo]').forEach(function (el) { el.textContent = m === 'bs' ? 'Bs' : '$'; });
      }
      var av = b.getAttribute('data-aviso');
      if (av !== null) {
        var a = document.getElementById('aviso-desc');
        if (a) a.classList.toggle('oculto', av !== 'si');
      }
    });
  });

  // Vista previa del teléfono (Nuevo cliente)
  var pre = document.getElementById('pref'), num = document.getElementById('numtel'), vp = document.getElementById('vista-tel');
  function tel() {
    if (!vp) return;
    var n = (num.value || '').replace(/\D/g, '').slice(0, 7);
    vp.textContent = '+58 ' + pre.value + ' ' + (n || '0000000');
  }
  if (pre && num) { pre.addEventListener('change', tel); num.addEventListener('input', tel); }

  // Motivo obligatorio: el botón de confirmar se habilita al escribir
  document.querySelectorAll('[data-motivo]').forEach(function (t) {
    var btn = document.getElementById(t.getAttribute('data-motivo'));
    if (!btn) return;
    function r() { btn.disabled = t.value.trim().length < 3; btn.style.opacity = btn.disabled ? .45 : 1; }
    t.addEventListener('input', r); r();
  });

  // Aviso demostrativo al pulsar acciones simuladas
  document.querySelectorAll('[data-demo]').forEach(function (b) {
    b.addEventListener('click', function (e) {
      e.preventDefault();
      var t = document.getElementById('toast');
      if (!t) { t = document.createElement('div'); t.id = 'toast'; t.setAttribute('role', 'status');
        t.style.cssText = 'position:fixed;left:50%;transform:translateX(-50%);bottom:96px;background:#432817;color:#fff;padding:10px 16px;border-radius:12px;font-size:14px;z-index:50;max-width:90%;text-align:center';
        document.body.appendChild(t); }
      t.textContent = b.getAttribute('data-demo'); t.style.display = 'block';
      clearTimeout(t._h); t._h = setTimeout(function () { t.style.display = 'none'; }, 2600);
    });
  });
  // Referencia del abono: se pide solo si la forma de pago lo exige (data-ref="si|no" en cada opción)
  var fpSel = document.getElementById('fp'), campoRef = document.getElementById('campo-ref');
  function refSegunPago() {
    if (!fpSel || !campoRef) return;
    var pide = fpSel.options[fpSel.selectedIndex].getAttribute('data-ref') === 'si';
    campoRef.classList.toggle('oculto', !pide);
  }
  if (fpSel) { fpSel.addEventListener('change', refSegunPago); refSegunPago(); }
})();
