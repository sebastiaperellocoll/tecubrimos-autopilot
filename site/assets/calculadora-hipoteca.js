/* Calculadora «¿Te compensa la bonificación de tu hipoteca?»
   (tecubrimos.com/calculadora-bonificacion-hipoteca/)

   Compara lo que se paga cada mes con los seguros del banco (tipo de interés bonificado) con lo que
   se pagaría con los seguros de la correduría (tipo sin bonificar). Todo se calcula en el navegador:
   no se envía nada salvo que la persona pulse WhatsApp o rellene el formulario.
   Las funciones de cálculo también se cargan desde Node en las pruebas (tests/test_calculadora.py). */
(function () {
  "use strict";

  var LIM = { capital: [1000, 5000000], meses: [1, 600], cuota: [1, 100000], tipo: [0, 20], precio: [0, 100000] };

  /* ───────────────────────── Números ───────────────────────── */

  function miles(entero) { return String(entero).replace(/\B(?=(\d{3})+(?!\d))/g, "."); }

  /** Lee un número escrito a la española («150.000», «2,75», «1.250,50») o con punto decimal («2.75»).
      clase: «dinero» (un punto seguido de tres cifras es de miles), «porcentaje» o «entero». */
  function leerNumero(texto, clase) {
    var s = String(texto == null ? "" : texto).replace(/[\s\u00a0€%]/g, "");
    if (!s || !/^[\d.,]+$/.test(s) || !/\d/.test(s)) return NaN;
    var coma = s.lastIndexOf(","), punto = s.lastIndexOf(".");
    if (coma >= 0 && punto >= 0) {
      s = coma > punto ? s.replace(/\./g, "").replace(",", ".") : s.replace(/,/g, "");
      if ((s.match(/\./g) || []).length > 1) return NaN;
    } else if (coma >= 0) {
      var c = s.split(",");
      if (c.length > 2) { if (clase === "porcentaje") return NaN; s = c.join(""); } else s = c.join(".");
    } else if (punto >= 0) {
      var p = s.split(".");
      if (p.length > 2) { if (clase === "porcentaje") return NaN; s = p.join(""); }
      else if (clase !== "porcentaje" && p[0].length && p[1].length === 3) s = p.join("");
    }
    var n = Number(s);
    if (!isFinite(n)) return NaN;
    if (clase === "entero" && Math.abs(n - Math.round(n)) > 1e-9) return NaN;
    return n;
  }

  function formatoEuros(n, decimales) {
    if (typeof n !== "number" || !isFinite(n)) return "—";
    var cent = Math.round(Math.abs(n) * (decimales ? 100 : 1));
    var txt = decimales ? miles(Math.floor(cent / 100)) + "," + ("0" + (cent % 100)).slice(-2) : miles(cent);
    return (n < 0 && cent > 0 ? "−" : "") + txt + "\u00a0€";
  }

  /** Importe al mes: sin céntimos a partir de 10 €, para que la cifra se lea de un vistazo. */
  function cifraMes(n) { return Math.abs(n) >= 10 ? formatoEuros(n, 0) : formatoEuros(n, 2); }

  function formatoEntrada(v, clase) {
    if (clase === "porcentaje") return String(Math.round(v * 1000) / 1000).replace(".", ",");
    if (clase === "entero") return String(Math.round(v));
    var cent = Math.round(v * 100), dec = cent % 100;
    return miles(Math.floor(cent / 100)) + (dec ? "," + ("0" + dec).slice(-2) : "");
  }

  function formatoTipo(n) { return formatoEntrada(n, "porcentaje") + "\u00a0%"; }

  function formatoPlazo(meses) {
    var m = Math.round(meses), a = Math.floor(m / 12), r = m % 12, partes = [];
    if (a) partes.push(a + (a === 1 ? " año" : " años"));
    if (r) partes.push(r + (r === 1 ? " mes" : " meses"));
    return partes.join(" y ") || "0 meses";
  }

  function lista(nombres) {
    return nombres.length < 2 ? nombres.join("") : nombres.slice(0, -1).join(", ") + " y " + nombres[nombres.length - 1];
  }

  /* ───────────────────────── Cálculo ───────────────────────── */

  /** Cuota mensual con cuota constante (sistema francés). */
  function cuotaMensual(capital, tipoAnual, meses) {
    var r = tipoAnual / 1200;
    if (r === 0) return capital / meses;
    return capital * r / (1 - Math.pow(1 + r, -meses));
  }

  /** Mensualidades que faltan para pagar «capital» con «cuota» (Infinity si la cuota no da para los intereses). */
  function mesesConCuota(capital, tipoAnual, cuota) {
    var r = tipoAnual / 1200;
    if (r === 0) return capital / cuota;
    var x = 1 - capital * r / cuota;
    return x <= 0 ? Infinity : -Math.log(x) / Math.log(1 + r);
  }

  function campo(texto, clase, lim, msgRango, ejemplo) {
    var t = String(texto == null ? "" : texto).trim();
    if (!t) return { vacio: true };
    var v = leerNumero(t, clase);
    if (isNaN(v)) return { error: clase === "entero" ? "Escribe un número entero, por ejemplo " + ejemplo + "." : "Escribe solo el número, por ejemplo " + ejemplo + "." };
    if (v < lim[0] || v > lim[1]) return { error: msgRango, valor: v };
    return { valor: v };
  }

  function suma(items, clave) { return items.reduce(function (t, s) { return t + s[clave]; }, 0); }

  /**
   * d: {modo: "meses"|"cuota", capital, meses, cuota, tipoCon, tipoSin, periodo: "ano"|"mes",
   *     seguros: [{nombre, banco, nuestro}]} con los textos tal como se escriben en el formulario.
   * Devuelve el estado («vacio», «umbral»: ya sabemos lo que vale la bonificación pero faltan precios,
   * «resultado») y todas las cifras al mes. balanceMes > 0 quiere decir que cambiarse ahorra dinero.
   */
  function comparar(d) {
    var r = { estado: "vacio", errores: {}, avisos: [], seguros: [], sinNuestro: [], sinBanco: [] };
    var modo = d.modo === "cuota" ? "cuota" : "meses";
    var campos = {
      capital: campo(d.capital, "dinero", LIM.capital, "Pon una cantidad entre 1.000 y 5.000.000 €.", "150.000"),
      tipoCon: campo(d.tipoCon, "porcentaje", LIM.tipo, "Pon un tipo entre 0 y 20 %.", "2,50"),
      tipoSin: campo(d.tipoSin, "porcentaje", LIM.tipo, "Pon un tipo entre 0 y 20 %.", "3,00")
    };
    if (modo === "meses") campos.meses = campo(d.meses, "entero", LIM.meses, "Pon entre 1 y 600 mensualidades.", "240");
    else campos.cuota = campo(d.cuota, "dinero", LIM.cuota, "Pon una cuota válida.", "700");
    var completo = true;
    Object.keys(campos).forEach(function (k) {
      if (campos[k].error) { r.errores[k] = campos[k].error; completo = false; } else if (campos[k].vacio) completo = false;
    });

    var periodo = d.periodo === "mes" ? "mes" : "ano", factor = periodo === "mes" ? 1 : 1 / 12;
    (d.seguros || []).forEach(function (s, i) {
      var b = campo(s.banco, "dinero", LIM.precio, "Pon un precio válido.", "420");
      var n = campo(s.nuestro, "dinero", LIM.precio, "Pon un precio válido.", "260");
      if (b.error) r.errores["banco-" + i] = b.error;
      if (n.error) r.errores["nuestro-" + i] = n.error;
      var nombre = String(s.nombre || "").trim() || "Seguro " + (i + 1);
      var bOk = !b.vacio && !b.error, nOk = !n.vacio && !n.error;
      if (bOk && nOk) r.seguros.push({ nombre: nombre, banco: b.valor, nuestro: n.valor });
      else if (bOk && n.vacio) r.sinNuestro.push({ nombre: nombre, banco: b.valor });
      else if (nOk && b.vacio) r.sinBanco.push(nombre);
    });
    if (!completo) return r;

    var cap = campos.capital.valor, tc = campos.tipoCon.valor, ts = campos.tipoSin.valor, meses, cuotaCon;
    if (modo === "meses") {
      meses = campos.meses.valor;
      cuotaCon = cuotaMensual(cap, tc, meses);
    } else {
      meses = mesesConCuota(cap, tc, campos.cuota.valor);
      if (!isFinite(meses) || meses > LIM.meses[1]) {
        r.errores.cuota = "Con esa cuota la hipoteca no se acabaría de pagar: revisa el capital, la cuota o el tipo.";
        return r;
      }
      if (meses < 1) { r.errores.cuota = "Esa cuota es mayor que lo que te queda por pagar: revisa el capital."; return r; }
      cuotaCon = campos.cuota.valor;
    }
    if (ts < tc) r.avisos.push("tipos");
    r.modo = modo; r.periodo = periodo; r.capital = cap; r.tipoCon = tc; r.tipoSin = ts; r.meses = meses;
    r.cuotaCon = cuotaCon;
    r.cuotaSin = cuotaMensual(cap, ts, meses);
    r.bonifMes = r.cuotaSin - cuotaCon;
    r.bonifAno = r.bonifMes * 12;
    r.bonifTotal = r.bonifMes * meses;
    r.bancoConocidoAno = (suma(r.seguros, "banco") + suma(r.sinNuestro, "banco")) * factor * 12;
    if (!r.seguros.length) {
      r.estado = "umbral";
      r.maxNuestroAno = r.bancoConocidoAno - r.bonifAno;
      return r;
    }
    r.segBancoMes = suma(r.seguros, "banco") * factor;
    r.segNuestroMes = suma(r.seguros, "nuestro") * factor;
    r.ahorroSegurosMes = r.segBancoMes - r.segNuestroMes;
    r.balanceMes = r.ahorroSegurosMes - r.bonifMes;
    r.balanceAno = r.balanceMes * 12;
    r.balanceTotal = r.balanceMes * meses;
    r.maxNuestroAno = (r.segBancoMes - r.bonifMes) * 12;
    r.veredicto = Math.abs(r.balanceMes) < 1 ? "igual" : r.balanceMes > 0 ? "cambiar" : "banco";
    r.estado = "resultado";
    return r;
  }

  /** Frases del resultado (las cifras van en <b>; los nombres de los seguros nunca van aquí). */
  function textos(r) {
    var t = { sticky: "Ver resultado" };
    if (r.estado === "vacio") return t;
    t.cuotas = (r.modo === "meses" ? Math.round(r.meses) + " mensualidades son " + formatoPlazo(r.meses) + ". " : "") +
      "Tu cuota: <b>" + formatoEuros(r.cuotaCon, 2) + "</b> al mes con bonificación y <b>" + formatoEuros(r.cuotaSin, 2) + "</b> sin ella.";
    if (r.estado === "umbral") {
      t.bonifMes = cifraMes(r.bonifMes) + " al mes";
      t.bonifSub = formatoEuros(r.bonifAno, 0) + " al año · " + formatoEuros(r.bonifTotal, 0) + " hasta acabar la hipoteca";
      if (r.bancoConocidoAno > 0) {
        t.umbral = r.maxNuestroAno > 0
          ? "Pagas <b>" + formatoEuros(r.bancoConocidoAno, 0) + "</b> al año por los seguros del banco. Te compensa cambiar si con nosotros te cuestan, en total, menos de <b>" + formatoEuros(r.maxNuestroAno, 0) + " al año</b>."
          : "La bonificación vale más que lo que pagas por los seguros del banco: te compensa seguir con ellos.";
      } else {
        t.umbral = "Es lo que te subiría la cuota si la pierdes. Pon lo que pagas por cada seguro y nuestro precio y te decimos si te compensa cambiar.";
      }
      t.sticky = "Bonificación: " + cifraMes(r.bonifMes) + "/mes";
      t.anuncio = "Tu bonificación vale " + t.bonifMes + ".";
      return t;
    }
    if (r.veredicto === "cambiar") {
      t.titulo = "Te sale a cuenta hacerlo con nosotros";
      t.cifra = "Ahorras " + cifraMes(r.balanceMes) + " al mes";
      t.sub = formatoEuros(r.balanceAno, 0) + " al año · " + formatoEuros(r.balanceTotal, 0) + " hasta acabar la hipoteca";
      t.sticky = "Ahorras " + cifraMes(r.balanceMes) + "/mes";
    } else if (r.veredicto === "banco") {
      t.titulo = "Hoy te compensa seguir con el banco";
      t.cifra = "Cambiar te costaría " + cifraMes(-r.balanceMes) + " al mes";
      t.sub = formatoEuros(-r.balanceAno, 0) + " al año. " + (r.maxNuestroAno > 0
        ? "Te compensaría si nuestros seguros te costaran menos de " + formatoEuros(r.maxNuestroAno, 0) + " al año en total."
        : "La bonificación vale más que todo lo que pagas por los seguros del banco.");
      t.sticky = "Mejor con el banco";
    } else {
      t.titulo = "Te sale prácticamente igual";
      t.cifra = "Diferencia: " + formatoEuros(Math.abs(r.balanceMes), 2) + " al mes";
      t.sub = "Decide por las coberturas y por quién te atiende cuando lo necesitas.";
      t.sticky = "Te sale igual";
    }
    t.explica = (r.bonifMes >= 0
      ? "Perder la bonificación te sube la cuota <b>" + formatoEuros(r.bonifMes, 2) + "</b> al mes. "
      : "Sin la bonificación la cuota te bajaría <b>" + formatoEuros(-r.bonifMes, 2) + "</b> al mes. ") +
      "Con nuestros seguros pagas <b>" + formatoEuros(Math.abs(r.ahorroSegurosMes), 2) + "</b> " + (r.ahorroSegurosMes >= 0 ? "menos" : "más") + " al mes.";
    t.anuncio = t.titulo + ". " + t.cifra + ".";
    return t;
  }

  function resultadoCorto(r) {
    if (r.veredicto === "cambiar") return "ahorraría " + cifraMes(r.balanceMes) + " al mes (" + formatoEuros(r.balanceAno, 0) + " al año)";
    if (r.veredicto === "banco") return "cambiar me costaría " + cifraMes(-r.balanceMes) + " al mes";
    return "me sale prácticamente igual";
  }

  function lineaSeguros(seguros, clave, periodo) {
    return seguros.map(function (s) { return s.nombre + " " + formatoEuros(s[clave], s[clave] % 1 ? 2 : 0); }).join(" · ") +
      (periodo === "mes" ? " al mes" : " al año");
  }

  function lineaHipoteca(r) {
    return "capital pendiente " + formatoEuros(r.capital, 0) + ", " +
      (r.modo === "cuota" ? "cuota de " + formatoEuros(r.cuotaCon, 2) + " (unas " + Math.round(r.meses) + " mensualidades)" : Math.round(r.meses) + " mensualidades") +
      ", tipo " + formatoTipo(r.tipoCon) + " con bonificación y " + formatoTipo(r.tipoSin) + " sin ella";
  }

  function mensajeWhatsApp(r, url) {
    var l = ["Hola, he hecho la cuenta en la calculadora de la hipoteca de tecubrimos.com:",
      "• Hipoteca: " + lineaHipoteca(r) + ".",
      "• Con el banco: " + lineaSeguros(r.seguros, "banco", r.periodo) + ".",
      "• Con vosotros: " + lineaSeguros(r.seguros, "nuestro", r.periodo) + ".",
      "Resultado: " + resultadoCorto(r) + ".",
      "¿Me ayudáis a revisarlo?"];
    if (url) l.push(url);
    return l.join("\n");
  }

  function resumenFormulario(r) {
    return ("Calculadora de la hipoteca: " + lineaHipoteca(r) + ". Banco: " + lineaSeguros(r.seguros, "banco", r.periodo) +
      ". Vuestro precio: " + lineaSeguros(r.seguros, "nuestro", r.periodo) + ". Resultado: " + resultadoCorto(r) + ".").replace(/\u00a0/g, " ").slice(0, 600);
  }

  var api = { leerNumero: leerNumero, formatoEuros: formatoEuros, formatoEntrada: formatoEntrada, formatoPlazo: formatoPlazo,
    cuotaMensual: cuotaMensual, mesesConCuota: mesesConCuota, comparar: comparar, textos: textos,
    mensajeWhatsApp: mensajeWhatsApp, resumenFormulario: resumenFormulario };
  if (typeof module === "object" && module.exports) { module.exports = api; return; }
  if (typeof document === "undefined") return;

  /* ───────────────────────── Página ───────────────────────── */

  var form = document.getElementById("calculadora");
  if (!form) return;
  var res = document.getElementById("resultado");
  var filasSeguro = document.getElementById("c-productos");
  var plantilla = document.getElementById("t-producto");
  var whatsapp = (form.getAttribute("data-whatsapp") || "").replace(/\D/g, "");
  var modo = "meses", contador = 0, ultimo = null;

  function salida(nombre) { return document.querySelector('[data-salida="' + nombre + '"]'); }
  function mostrar(el, si) { if (el) el.hidden = !si; }
  function periodo() { var p = form.querySelector('input[name="periodo"]:checked'); return p ? p.value : "ano"; }

  function actualizarUnidades() {
    var u = periodo() === "mes" ? "€/mes" : "€/año";
    filasSeguro.querySelectorAll("[data-unidad]").forEach(function (s) { s.textContent = u; });
  }

  function anadirSeguro(nombre, banco, nuestro, enfocar) {
    contador += 1;
    var fila = plantilla.content.firstElementChild.cloneNode(true);
    fila.querySelectorAll("[data-campo]").forEach(function (caja) {
      var input = caja.querySelector("input");
      input.id = "c-" + caja.getAttribute("data-campo") + "-" + contador;
      caja.querySelector("label").setAttribute("for", input.id);
    });
    fila.querySelector('[name="p_nombre"]').value = nombre || "";
    fila.querySelector('[name="p_banco"]').value = banco || "";
    fila.querySelector('[name="p_nuestro"]').value = nuestro || "";
    fila.querySelector(".calc-quitar").addEventListener("click", function () {
      fila.remove();
      pintar();
      var otra = filasSeguro.querySelector('[name="p_nombre"]');
      (otra || document.getElementById("c-anadir")).focus();
    });
    filasSeguro.appendChild(fila);
    actualizarUnidades();
    if (enfocar) fila.querySelector('[name="p_nombre"]').focus();
  }

  function leerFormulario() {
    var el = form.elements;
    return {
      modo: modo, capital: el.capital.value, meses: el.meses.value, cuota: el.cuota.value,
      tipoCon: el.tipo_con.value, tipoSin: el.tipo_sin.value, periodo: periodo(),
      seguros: Array.prototype.map.call(filasSeguro.querySelectorAll(".calc-producto"), function (f) {
        return { nombre: f.querySelector('[name="p_nombre"]').value, banco: f.querySelector('[name="p_banco"]').value,
                 nuestro: f.querySelector('[name="p_nuestro"]').value };
      })
    };
  }

  function marcar(input, error, mensaje) {
    var visible = !!mensaje && input.getAttribute("data-tocado") === "1";
    error.textContent = visible ? mensaje : "";
    if (visible) input.setAttribute("aria-invalid", "true"); else input.removeAttribute("aria-invalid");
  }

  function mostrarErrores(r) {
    [["capital", "capital"], ["meses", "meses"], ["cuota", "cuota"], ["tipo_con", "tipoCon"], ["tipo_sin", "tipoSin"]].forEach(function (par) {
      marcar(form.elements[par[0]], form.querySelector('[data-err="' + par[1] + '"]'), r.errores[par[1]]);
    });
    filasSeguro.querySelectorAll(".calc-producto").forEach(function (f, i) {
      ["banco", "nuestro"].forEach(function (k) {
        var caja = f.querySelector('[data-campo="' + k + '"]');
        marcar(caja.querySelector("input"), caja.querySelector(".err"), r.errores[k + "-" + i]);
      });
    });
  }

  function enlace(d) {
    var q = new URLSearchParams();
    var poner = function (clave, texto, clase) {
      var v = leerNumero(texto, clase);
      if (!isNaN(v)) q.set(clave, String(Math.round(v * 1000) / 1000));
    };
    poner("capital", d.capital, "dinero");
    if (d.modo === "cuota") poner("cuota", d.cuota, "dinero"); else poner("meses", d.meses, "entero");
    poner("con", d.tipoCon, "porcentaje");
    poner("sin", d.tipoSin, "porcentaje");
    if (d.periodo === "mes") q.set("periodo", "mes");
    d.seguros.forEach(function (s) {
      var b = leerNumero(s.banco, "dinero"), n = leerNumero(s.nuestro, "dinero");
      if (isNaN(b) && isNaN(n)) return;
      q.append("seguro", [String(s.nombre || "").replace(/[~]/g, " ").trim().slice(0, 40),
        isNaN(b) ? "" : String(Math.round(b * 100) / 100), isNaN(n) ? "" : String(Math.round(n * 100) / 100)].join("~"));
    });
    return window.location.origin + window.location.pathname + "?" + q.toString();
  }

  function pintar() {
    var d = leerFormulario(), r = comparar(d), t = textos(r);
    ultimo = { d: d, r: r, t: t };
    mostrarErrores(r);

    var cuotas = salida("cuotas");
    if (t.cuotas) cuotas.innerHTML = t.cuotas;
    mostrar(cuotas, !!t.cuotas);
    var mc = salida("meses-cuota");
    if (r.modo === "cuota" && r.meses) mc.textContent = "Te quedan unas " + Math.round(r.meses) + " mensualidades (" + formatoPlazo(r.meses) + ").";
    mostrar(mc, r.modo === "cuota" && !!r.meses);
    mostrar(salida("aviso-tipos"), r.avisos.indexOf("tipos") >= 0);

    var partes = [];
    if (r.seguros.length && r.sinNuestro.length) {
      partes.push("Falta nuestro precio de " + lista(r.sinNuestro.map(function (s) { return s.nombre; })) + ": de momento no entra en la cuenta.");
    }
    if (r.sinBanco.length) partes.push("Falta lo que pagas al banco por " + lista(r.sinBanco) + ".");
    var aviso = salida("aviso-seguros");
    aviso.textContent = partes.join(" ");
    mostrar(aviso, partes.length > 0);

    res.setAttribute("data-estado", r.estado);
    if (r.veredicto) res.setAttribute("data-veredicto", r.veredicto); else res.removeAttribute("data-veredicto");
    ["vacio", "umbral", "resultado"].forEach(function (e) { mostrar(res.querySelector('[data-bloque="' + e + '"]'), r.estado === e); });
    if (r.estado === "umbral") {
      salida("bonif-mes").textContent = t.bonifMes;
      salida("bonif-sub").textContent = t.bonifSub;
      salida("umbral-texto").innerHTML = t.umbral;
    } else if (r.estado === "resultado") {
      salida("titulo").textContent = t.titulo;
      salida("cifra").textContent = t.cifra;
      salida("sub").textContent = t.sub;
      salida("cuota-con").textContent = formatoEuros(r.cuotaCon, 2);
      salida("cuota-sin").textContent = formatoEuros(r.cuotaSin, 2);
      salida("seg-banco").textContent = formatoEuros(r.segBancoMes, 2);
      salida("seg-nuestro").textContent = formatoEuros(r.segNuestroMes, 2);
      salida("total-banco").textContent = formatoEuros(r.cuotaCon + r.segBancoMes, 2);
      salida("total-nuestro").textContent = formatoEuros(r.cuotaSin + r.segNuestroMes, 2);
      salida("explica").innerHTML = t.explica;
      var wa = res.querySelector('[data-accion="whatsapp"]');
      if (wa && whatsapp) wa.href = "https://wa.me/" + whatsapp + "?text=" + encodeURIComponent(mensajeWhatsApp(r, enlace(d)));
    }
    var sticky = document.querySelector(".sticky-cta .btn-primary");
    if (sticky) sticky.textContent = t.sticky;
  }

  function anunciar() {
    var el = salida("anuncio");
    if (el && ultimo) el.textContent = ultimo.t.anuncio || "";
  }

  function cambiarModo(nuevo, enfocar) {
    modo = nuevo === "cuota" ? "cuota" : "meses";
    form.querySelectorAll("[data-modo]").forEach(function (c) { c.hidden = c.getAttribute("data-modo") !== modo; });
    if (enfocar) form.elements[modo].focus();
    pintar();
  }

  function desdeEnlace() {
    var q = new URLSearchParams(window.location.search);
    if (!q.has("capital") && !q.has("seguro")) return false;
    var poner = function (nombre, valor, clase) {
      var v = leerNumero(valor, clase);
      if (valor == null || isNaN(v)) return;
      form.elements[nombre].value = formatoEntrada(v, clase);
      form.elements[nombre].setAttribute("data-tocado", "1");
    };
    poner("capital", q.get("capital"), "dinero");
    if (q.get("cuota")) { cambiarModo("cuota", false); poner("cuota", q.get("cuota"), "dinero"); }
    else poner("meses", q.get("meses"), "entero");
    poner("tipo_con", q.get("con"), "porcentaje");
    poner("tipo_sin", q.get("sin"), "porcentaje");
    if (q.get("periodo") === "mes") form.querySelector('input[name="periodo"][value="mes"]').checked = true;
    var seguros = q.getAll("seguro").slice(0, 12);
    seguros.forEach(function (s) {
      var p = s.split("~"), b = leerNumero(p[1], "dinero"), n = leerNumero(p[2], "dinero");
      anadirSeguro((p[0] || "").slice(0, 40), isNaN(b) ? "" : formatoEntrada(b, "dinero"), isNaN(n) ? "" : formatoEntrada(n, "dinero"));
    });
    return seguros.length > 0;
  }

  form.addEventListener("submit", function (e) { e.preventDefault(); });
  form.addEventListener("input", pintar);
  form.addEventListener("change", function (e) {
    if (e.target.name === "periodo") { actualizarUnidades(); pintar(); anunciar(); }
  });
  form.addEventListener("focusout", function (e) {
    var input = e.target;
    if (!input || input.tagName !== "INPUT" || input.type === "radio") return;
    input.setAttribute("data-tocado", "1");
    var clase = input.getAttribute("data-clase"), v = clase ? leerNumero(input.value, clase) : NaN;
    if (clase && !isNaN(v)) input.value = formatoEntrada(v, clase);
    pintar();
    anunciar();
  });
  form.querySelectorAll("[data-cambiar-modo]").forEach(function (b) {
    b.addEventListener("click", function () { cambiarModo(b.getAttribute("data-cambiar-modo"), true); });
  });
  document.getElementById("c-anadir").addEventListener("click", function () { anadirSeguro("", "", "", true); pintar(); });

  var llamar = res.querySelector('[data-accion="llamar"]');
  var comentario = document.getElementById("f-comentario");
  if (comentario) comentario.addEventListener("input", function () { comentario.removeAttribute("data-auto"); });
  if (llamar) llamar.addEventListener("click", function () {
    if (!comentario || !ultimo || ultimo.r.estado !== "resultado") return;
    if (!comentario.value.trim() || comentario.getAttribute("data-auto") === "1") {
      comentario.value = resumenFormulario(ultimo.r);
      comentario.setAttribute("data-auto", "1");
    }
  });

  var compartir = res.querySelector('[data-accion="compartir"]');
  if (compartir) compartir.addEventListener("click", function () {
    var url = enlace(leerFormulario());
    var hecho = function () {
      var antes = compartir.textContent;
      compartir.textContent = "Enlace copiado";
      setTimeout(function () { compartir.textContent = antes; }, 2500);
    };
    if (navigator.share) {
      navigator.share({ title: document.title, text: "Mi cálculo de la bonificación de la hipoteca", url: url }).catch(function () {});
    } else if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(url).then(hecho, function () { window.prompt("Copia este enlace:", url); });
    } else {
      window.prompt("Copia este enlace:", url);
    }
  });

  if (!desdeEnlace()) { anadirSeguro("Seguro de vida"); anadirSeguro("Seguro de hogar"); }
  actualizarUnidades();
  pintar();
})();
