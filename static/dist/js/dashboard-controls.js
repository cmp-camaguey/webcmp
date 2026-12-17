/*
 * Avisos, actualizaciones y tema del dashboard.
 *
 * Se renderizan una sola vez, en el header horizontal (escritorio). Debajo de
 * 992px el header se oculta y el mismo nodo se mueve a la fila del menu de
 * usuario del sidebar: los iconos quedan junto al avatar, sin una segunda
 * barra y sin ids duplicados para los scripts que los buscan.
 *
 * Sin bundler y sin dependencias: JS vanilla, como el resto del proyecto.
 */
(function () {
  'use strict';

  var controls = document.getElementById('dashboard-controls');
  var mobileSlot = document.getElementById('dashboard-controls-mobile-slot');
  if (!controls || !mobileSlot) {
    return;
  }

  // El header es el padre original; se guarda antes de cualquier movimiento.
  var desktopSlot = controls.parentNode;
  var desktop = window.matchMedia('(min-width: 992px)');

  function place() {
    var target = desktop.matches ? desktopSlot : mobileSlot;
    if (controls.parentNode !== target) {
      target.appendChild(controls);
    }
  }

  place();

  if (desktop.addEventListener) {
    desktop.addEventListener('change', place);
  } else if (desktop.addListener) {
    desktop.addListener(place);
  }

  // `change` no siempre llega (por ejemplo al cambiar el viewport desde
  // herramientas de desarrollo). `resize` cubre ese caso y no mueve nada si el
  // grupo ya esta en su sitio.
  window.addEventListener('resize', place);
})();
