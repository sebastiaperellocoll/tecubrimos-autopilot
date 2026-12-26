/* Formulario «Pide tu precio» de Te Cubrimos.
   - Con data-endpoint: envía la solicitud a ese servicio (Formspree, un CRM…) y da las gracias.
   - Sin endpoint: abre WhatsApp (si hay número) o el correo del visitante con los datos ya escritos.
   No guarda nada en el navegador ni usa cookies. */
(function () {
  "use strict";
  var NOMBRES = { salud: "salud", vida: "vida", decesos: "decesos", baja: "baja laboral (ILT)" };
  var params = new URLSearchParams(window.location.search);
  var inicio = Date.now();

  function limpiarTelefono(v) { return (v || "").replace(/[\s.\-()]/g, ""); }
  function telefonoValido(v) { return /^(\+34|0034)?[6789]\d{8}$/.test(limpiarTelefono(v)); }

  function productoActual(form) {
    var el = form.querySelector('input[name="producto"]:checked') || form.querySelector('input[type="hidden"][name="producto"]');
    return el ? el.value : "";
  }

  function sincronizarCampos(form) {
    var p = productoActual(form);
    form.querySelectorAll("[data-solo]").forEach(function (el) {
      var visible = !p || el.getAttribute("data-solo").split(" ").indexOf(p) >= 0;
      el.hidden = !visible;
      if (!visible) el.querySelectorAll("select, input").forEach(function (c) { c.value = ""; });
    });
  }

  function marcarError(form, campo, texto) {
    var p = form.querySelector('[data-err="' + campo + '"]');
    if (p) p.textContent = texto || "";
    var input = form.elements[campo];
    if (input && input.setAttribute && !(input instanceof RadioNodeList)) {
      if (texto) input.setAttribute("aria-invalid", "true"); else input.removeAttribute("aria-invalid");
    }
  }

  function validar(form) {
    var errores = [];
    function err(campo, texto) { errores.push(campo); marcarError(form, campo, texto); }
    ["producto", "nombre", "telefono", "email", "edad", "cp", "privacidad"].forEach(function (c) { marcarError(form, c, ""); });
    if (!productoActual(form)) err("producto", "Elige qué seguro buscas.");
    var nombre = form.elements.nombre.value.trim();
    if (nombre.length < 2) err("nombre", "Escribe tu nombre.");
    var tel = form.elements.telefono.value.trim();
    if (!tel) err("telefono", "Escribe un teléfono para poder llamarte.");
    else if (!telefonoValido(tel)) err("telefono", "Escribe un teléfono español de 9 cifras.");
    var email = form.elements.email.value.trim();
    if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) err("email", "Revisa el email.");
    var edad = form.elements.edad.value.trim();
    if (edad && !(/^\d{1,3}$/.test(edad) && +edad <= 110)) err("edad", "Escribe la edad en años.");
    var cp = form.elements.cp.value.trim();
    if (cp && !/^(0[1-9]|[1-4]\d|5[0-2])\d{3}$/.test(cp)) err("cp", "Escribe un código postal de 5 cifras.");
    if (!form.elements.privacidad.checked) err("privacidad", "Para poder llamarte necesitamos que aceptes la información de protección de datos.");
    return errores;
  }

  function datos(form) {
    var d = {};
    new FormData(form).forEach(function (v, k) { if (k.charAt(0) !== "_") d[k] = String(v).trim(); });
    return d;
  }

  function mensaje(d) {
    var lineas = [d.asunto || ("Hola, quiero precio de un seguro de " + (NOMBRES[d.producto] || d.producto) + ".")];
    lineas.push("Nombre: " + d.nombre, "Teléfono: " + d.telefono);
    if (d.email) lineas.push("Email: " + d.email);
    if (d.edad) lineas.push("Edad: " + d.edad);
    if (d.cp) lineas.push("Código postal: " + d.cp);
    if (d.personas) lineas.push("Personas a asegurar: " + d.personas);
    if (d.capital) lineas.push("Capital: " + d.capital);
    if (d.profesion) lineas.push("Profesión: " + d.profesion);
    if (d.subsidio) lineas.push("Cobrar por día de baja: " + d.subsidio);
    if (d.horario) lineas.push("Cuándo llamarme: " + d.horario);
    if (d.comentario) lineas.push("Comentario: " + d.comentario);
    lineas.push("He leído la información sobre protección de datos.");
    lineas.push("Comunicaciones comerciales: " + (d.comunicaciones === "sí" ? "sí" : "no"));
    lineas.push("(Enviado desde tecubrimos.com, " + d.origen + ")");
    return lineas.join("\n");
  }

  function gracias(form, d) {
    var tel = form.getAttribute("data-telefono");
    form.innerHTML = '<div class="form-ok" tabindex="-1"><h2>¡Gracias, <span></span>!</h2>' +
      "<p>Hemos recibido tu solicitud. Te llamaremos lo antes posible, en horario de oficina.</p>" +
      '<p>Si lo prefieres, llámanos tú al <a href="tel:' + tel.replace(/\s/g, "") + '">' + tel + "</a>.</p></div>";
    form.querySelector(".form-ok span").textContent = (d && d.nombre) ? d.nombre.split(" ")[0] : "";
    form.querySelector(".form-ok").focus();
  }

  document.querySelectorAll("form.lead-form").forEach(function (form) {
    var comentarioUrl = (params.get("comentario") || "").slice(0, 300);
    var campoComentario = form.querySelector('[name="comentario"]');
    if (comentarioUrl && campoComentario && !campoComentario.value) campoComentario.value = comentarioUrl;
    var pedido = params.get("producto");
    if (pedido) {
      var radio = form.querySelector('input[name="producto"][value="' + pedido.replace(/[^a-z]/g, "") + '"]');
      if (radio) radio.checked = true;
    }
    var origen = window.location.pathname;
    if (params.get("desde")) origen += " · " + params.get("desde").slice(0, 80);
    ["utm_source", "utm_medium", "utm_campaign", "utm_content"].forEach(function (k) {
      if (params.get(k)) origen += " · " + k.replace("utm_", "") + "=" + params.get(k).slice(0, 60);
    });
    if (form.elements.origen) form.elements.origen.value = origen;
    sincronizarCampos(form);
    form.querySelectorAll('input[name="producto"]').forEach(function (r) {
      r.addEventListener("change", function () { sincronizarCampos(form); marcarError(form, "producto", ""); });
    });

    var alt = form.querySelector('[data-alt="email"]');
    if (alt) alt.addEventListener("click", function () { enviar("email"); });
    form.addEventListener("submit", function (ev) { ev.preventDefault(); enviar("auto"); });

    function enviar(modo) {
      var estado = form.querySelector(".form-status");
      if (form.elements._gotcha && form.elements._gotcha.value) { gracias(form, null); return; }
      var errores = validar(form);
      if (errores.length) {
        var primero = form.elements[errores[0]];
        if (primero && primero.focus && !(primero instanceof RadioNodeList)) primero.focus();
        else if (primero && primero[0]) primero[0].focus();
        estado.textContent = "Revisa los campos marcados.";
        return;
      }
      var d = datos(form);
      var producto = NOMBRES[d.producto] || d.producto;
      if (form.elements._subject) form.elements._subject.value = "Solicitud de precio: seguro de " + producto + " (" + d.nombre + ")";
      var endpoint = form.getAttribute("data-endpoint");
      var wa = (form.getAttribute("data-whatsapp") || "").replace(/\D/g, "");
      var email = form.getAttribute("data-email");
      var boton = form.querySelector('button[type="submit"]');

      if (endpoint) {
        if (Date.now() - inicio < 2500) { gracias(form, d); return; }
        boton.disabled = true;
        estado.textContent = "Enviando…";
        fetch(endpoint, { method: "POST", body: new FormData(form), headers: { "Accept": "application/json" } })
          .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); gracias(form, d); })
          .catch(function () {
            boton.disabled = false;
            estado.innerHTML = "";
            var aviso = document.createElement("span");
            aviso.textContent = "No hemos podido enviar la solicitud. Inténtalo de nuevo o llámanos al " + form.getAttribute("data-telefono") + ".";
            estado.appendChild(aviso);
          });
        return;
      }
      var texto = mensaje(d);
      if (wa && modo !== "email") {
        window.location.href = "https://wa.me/" + wa + "?text=" + encodeURIComponent(texto);
        estado.textContent = "Hemos abierto WhatsApp con tus datos: solo falta pulsar Enviar.";
      } else {
        window.location.href = "mailto:" + email + "?subject=" + encodeURIComponent("Solicitud de precio: seguro de " + producto) +
          "&body=" + encodeURIComponent(texto);
        estado.textContent = "Hemos abierto tu correo con los datos: solo falta pulsar Enviar. Si no se ha abierto, escríbenos a " +
          email + " o llámanos al " + form.getAttribute("data-telefono") + ".";
      }
    }
  });
})();
