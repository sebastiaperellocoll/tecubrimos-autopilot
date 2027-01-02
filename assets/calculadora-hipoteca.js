/* Calculadora «¿Te compensa la bonificación de tu hipoteca?»
   (tecubrimos.com/calculadora-bonificacion-hipoteca/)

   Cada seguro que el cliente tiene con el banco lleva su precio, la bonificación que le da (lo que le
   rebaja el tipo de interés) y nuestro precio. Si pasa un seguro a la correduría, el tipo sube su
   bonificación; la calculadora prueba todas las combinaciones y dice cuál sale mejor, seguro a seguro.
   Todo se calcula en el navegador: no se envía nada salvo que la persona pulse WhatsApp o el formulario.
   Las funciones de cálculo también se cargan desde Node en las pruebas (tests/test_calculadora.py). */
(function () {
  "use strict";

  var LIM = { capital: [1000, 5000000], meses: [1, 600], cuota: [1, 100000], tipo: [0, 20], precio: [0, 100000],
              bonificacion: [0, 3], filas: 12 };

  /* ───────────────────────── Números ───────────────────────── */

  function miles(entero) { return String(entero).replace(/\B(?=(\d{3})+(?!\d))/g, "."); }

  /** Lee un número escrito a la española («150.000», «2,75», «1.250,50») o con punto decimal («2.75»).
      clase: «dinero» (un punto seguido de tres cifras es de miles), «porcentaje», «bonificacion» o «entero».
      En «bonificacion», un número entre 3 y 300 se entiende en puntos básicos: «20» es 0,20 %. */
  function leerNumero(texto, clase) {
    var s = String(texto == null ? "" : texto).replace(/[\s\u00a0€%]/g, "");
    if (!s || !/^[\d.,]+$/.test(s) || !/\d/.test(s)) return NaN;
    var decimal = clase === "porcentaje" || clase === "bonificacion";
    var coma = s.lastIndexOf(","), punto = s.lastIndexOf(".");
    if (coma >= 0 && punto >= 0) {
      s = coma > punto ? s.replace(/\./g, "").replace(",", ".") : s.replace(/,/g, "");
      if ((s.match(/\./g) || []).length > 1) return NaN;
    } else if (coma >= 0) {
      var c = s.split(",");
      if (c.length > 2) { if (decimal) return NaN; s = c.join(""); } else s = c.join(".");
    } else if (punto >= 0) {
      var p = s.split(".");
      if (p.length > 2) { if (decimal) return NaN; s = p.join(""); }
      else if (!decimal && p[0].length && p[1].length === 3) s = p.join("");
    }
    var n = Number(s);
    if (!isFinite(n)) return NaN;
    if (clase === "entero" && Math.abs(n - Math.round(n)) > 1e-9) return NaN;
    if (clase === "bonificacion" && n > 3 && n <= 300) n = n / 100;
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
    if (clase === "bonificacion") return (Math.round(v * 100) / 100).toFixed(2).replace(".", ",");
    if (clase === "porcentaje") return String(Math.round(v * 1000) / 1000).replace(".", ",");
    if (clase === "entero") return String(Math.round(v));
    var cent = Math.round(v * 100), dec = cent % 100;
    return miles(Math.floor(cent / 100)) + (dec ? "," + ("0" + dec).slice(-2) : "");
  }

  function formatoTipo(n) { return formatoEntrada(n, "porcentaje") + "\u00a0%"; }
  function formatoBonif(n) { return formatoEntrada(n, "bonificacion") + "\u00a0%"; }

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
   * d: {modo: "meses"|"cuota", capital, meses, cuota, tipo, periodo: "ano"|"mes",
   *     seguros: [{nombre, banco, bonif, nuestro}]} con los textos tal como se escriben en el formulario.
   * Precios por año internamente. Estados: «vacio» (falta la hipoteca), «umbral» (ningún seguro con los tres
   * datos: decimos lo que vale cada bonificación y el precio con el que compensaría) y «resultado».
   * En «resultado», r.esc es el escenario que se enseña: S (los seguros que se cambian), tipo y cuota nuevos y
   * balanceMes (> 0: cambiarse ahorra dinero).
   */
  function comparar(d) {
    var r = { estado: "vacio", errores: {}, filas: [], cotizados: [], pendientes: [], incompletos: [] };
    var modo = d.modo === "cuota" ? "cuota" : "meses";
    var campos = {
      capital: campo(d.capital, "dinero", LIM.capital, "Pon una cantidad entre 1.000 y 5.000.000 €.", "150.000"),
      tipo: campo(d.tipo, "porcentaje", LIM.tipo, "Pon un tipo entre 0 y 20 %.", "2,75")
    };
    if (modo === "meses") campos.meses = campo(d.meses, "entero", LIM.meses, "Pon entre 1 y 600 mensualidades.", "240");
    else campos.cuota = campo(d.cuota, "dinero", LIM.cuota, "Pon una cuota válida.", "700");
    var completo = true;
    Object.keys(campos).forEach(function (k) {
      if (campos[k].error) { r.errores[k] = campos[k].error; completo = false; } else if (campos[k].vacio) completo = false;
    });

    var periodo = d.periodo === "mes" ? "mes" : "ano", aAno = periodo === "mes" ? 12 : 1;
    r.periodo = periodo;
    (d.seguros || []).slice(0, LIM.filas).forEach(function (s, i) {
      var b = campo(s.banco, "dinero", LIM.precio, "Pon un precio válido.", "420");
      var bo = campo(s.bonif, "bonificacion", LIM.bonificacion, "Pon la bonificación en %, por ejemplo 0,20.", "0,20");
      var n = campo(s.nuestro, "dinero", LIM.precio, "Pon un precio válido.", "260");
      if (b.error) r.errores["banco-" + i] = b.error;
      if (bo.error) r.errores["bonif-" + i] = bo.error;
      if (n.error) r.errores["nuestro-" + i] = n.error;
      var ok = function (c) { return !c.vacio && !c.error; };
      var f = { i: i, nombre: String(s.nombre || "").trim() || "Seguro " + (i + 1),
                banco: ok(b) ? b.valor * aAno : null, bonif: ok(bo) ? bo.valor : null, nuestro: ok(n) ? n.valor * aAno : null };
      r.filas.push(f);
      if (f.banco !== null && f.bonif !== null && f.nuestro !== null) r.cotizados.push(f);
      else if (f.banco !== null && f.bonif !== null) r.pendientes.push(f);
      else if (f.nuestro !== null) r.incompletos.push(f);
    });
    if (!completo) return r;

    var cap = campos.capital.valor, tc = campos.tipo.valor, meses, cuotaCon;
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
    r.modo = modo; r.capital = cap; r.tipoCon = tc; r.meses = meses; r.cuotaCon = cuotaCon;

    // Cada seguro por separado (los demás se quedan en el banco).
    r.filas.forEach(function (f) {
      if (f.bonif === null) return;
      f.valorAno = (cuotaMensual(cap, tc + f.bonif, meses) - cuotaCon) * 12;
      if (f.banco !== null) f.maxNuestroAno = f.banco - f.valorAno;
      if (f.banco !== null && f.nuestro !== null) {
        f.ahorroAno = f.banco - f.nuestro;
        f.netoAno = f.ahorroAno - f.valorAno;
        f.estado = f.netoAno >= 12 ? "cambiar" : f.netoAno <= -12 ? "banco" : "igual";
      }
    });

    if (!r.cotizados.length) {
      r.estado = "umbral";
      var conBonif = r.pendientes;
      if (conBonif.length) {
        r.bonifTotal = suma(conBonif, "bonif");
        r.valorMes = cuotaMensual(cap, tc + r.bonifTotal, meses) - cuotaCon;
        r.valorAno = r.valorMes * 12;
      }
      return r;
    }

    var Q = r.cotizados, bancoQ = suma(Q, "banco") / 12;
    function escenario(S) {
      var tipoSin = tc + suma(S, "bonif"), cuotaSin = cuotaMensual(cap, tipoSin, meses);
      var nuevo = (suma(S, "nuestro") + suma(Q.filter(function (f) { return S.indexOf(f) < 0; }), "banco")) / 12;
      var e = { S: S, tipoSin: tipoSin, cuotaSin: cuotaSin, bonifMes: cuotaSin - cuotaCon, segBancoMes: bancoQ, segNuevoMes: nuevo,
                ahorroSegurosMes: bancoQ - nuevo };
      e.balanceMes = e.ahorroSegurosMes - e.bonifMes;
      return e;
    }
    var mejor = escenario([]);
    for (var mask = 1; mask < (1 << Q.length); mask++) {
      var S = Q.filter(function (f, j) { return mask & (1 << j); });
      var e = escenario(S);
      if (e.balanceMes > mejor.balanceMes + 1e-9) mejor = e;
    }
    r.todo = escenario(Q);
    r.mejor = mejor;
    if (mejor.balanceMes >= 1) { r.veredicto = "cambiar"; r.esc = mejor; }
    else if (r.todo.balanceMes > -1) { r.veredicto = "igual"; r.esc = r.todo; }
    else { r.veredicto = "banco"; r.esc = r.todo; }
    r.parcial = r.veredicto === "cambiar" && mejor.S.length < Q.length;
    r.balanceMes = r.esc.balanceMes;
    r.balanceAno = r.balanceMes * 12;
    r.balanceTotal = r.balanceMes * meses;
    r.estado = "resultado";
    return r;
  }

  /** Precio al año en el periodo que eligió la persona. */
  function enPeriodo(vAno, periodo) {
    return periodo === "mes" ? formatoEuros(vAno / 12, 2) + " al mes" : formatoEuros(vAno, 0) + " al año";
  }

  /** Una línea por seguro: {nombre, etiqueta, texto} (texto plano: el nombre lo escribe la persona). */
  function detalleSeguros(r) {
    var p = r.periodo, items = [];
    var vale = function (f) { return f.bonif > 0 ? "su bonificación (" + formatoBonif(f.bonif) + ") vale " + enPeriodo(f.valorAno, p) : "no te bonifica nada"; };
    var compensaria = function (f) {
      return f.maxNuestroAno > 0 ? "Te compensaría cambiarlo por menos de " + enPeriodo(f.maxNuestroAno, p) + "."
                                 : "Su bonificación vale más que lo que pagas por él.";
    };
    if (r.estado === "umbral") {
      r.pendientes.forEach(function (f) {
        items.push({ nombre: f.nombre, etiqueta: f.maxNuestroAno > 0 ? "Precio para cambiar" : "Mejor en el banco", tipo: f.maxNuestroAno > 0 ? "info" : "banco",
                     texto: (f.bonif > 0 ? "Su bonificación (" + formatoBonif(f.bonif) + ") vale " + enPeriodo(f.valorAno, p) + ". " : "No te bonifica nada. ") + compensaria(f) });
      });
      return items;
    }
    if (r.estado !== "resultado") return items;
    r.cotizados.forEach(function (f) {
      var ahorro = f.ahorroAno >= 0 ? "Ahorras " + enPeriodo(f.ahorroAno, p) + " en el seguro"
                                    : "Con nosotros te costaría " + enPeriodo(-f.ahorroAno, p) + " más";
      if (f.estado === "cambiar") {
        items.push({ nombre: f.nombre, etiqueta: "Cámbialo", tipo: "cambiar", texto: ahorro + " y " + vale(f) + ": ganas " + enPeriodo(f.netoAno, p) + "." });
      } else if (f.estado === "banco") {
        items.push({ nombre: f.nombre, etiqueta: "Mejor en el banco", tipo: "banco", texto: ahorro + (f.ahorroAno >= 0 ? ", pero " : " y ") + vale(f) + ". " + compensaria(f) });
      } else {
        items.push({ nombre: f.nombre, etiqueta: "Casi igual", tipo: "igual", texto: ahorro + " y " + vale(f) + "." });
      }
    });
    r.pendientes.forEach(function (f) {
      items.push({ nombre: f.nombre, etiqueta: "Sin nuestro precio", tipo: "info",
                   texto: "Se queda en el banco y mantienes su bonificación. " + compensaria(f) });
    });
    return items;
  }

  /** Frases del resultado (las cifras van en <b>; los nombres de los seguros nunca van aquí). */
  function textos(r) {
    var t = { sticky: "Ver resultado" };
    if (r.estado === "vacio") return t;
    t.cuotas = (r.modo === "meses" ? Math.round(r.meses) + " mensualidades son " + formatoPlazo(r.meses) + ". " : "") +
      "Tu cuota ahora: <b>" + formatoEuros(r.cuotaCon, 2) + "</b> al mes.";
    if (r.estado === "umbral") {
      if (r.bonifTotal !== undefined) {
        t.titulo = r.pendientes.length > 1 ? "Tus bonificaciones valen" : "Tu bonificación vale";
        t.cifra = cifraMes(r.valorMes) + " al mes";
        t.sub = formatoEuros(r.valorAno, 0) + " al año por " + formatoBonif(r.bonifTotal) + " de rebaja en el tipo";
        t.explica = "Es lo que te subiría la cuota si quitaras esos seguros del banco. Pon nuestro precio en cada uno y te decimos si te compensa cambiarte.";
        t.sticky = "Bonificación: " + cifraMes(r.valorMes) + "/mes";
        t.anuncio = t.titulo + " " + t.cifra + ".";
      } else {
        t.titulo = "Tu cuota de ahora";
        t.cifra = formatoEuros(r.cuotaCon, 2) + " al mes";
        t.sub = "Con el tipo del " + formatoTipo(r.tipoCon) + ".";
        t.explica = "Ahora, de cada seguro que tienes con el banco, pon lo que te cuesta, cuánto te bonifica y nuestro precio.";
        t.anuncio = "Tu cuota es de " + t.cifra + ".";
      }
      return t;
    }
    var e = r.esc, nombres = function (S) { return S.map(function (f) { return f.nombre; }); };
    if (r.veredicto === "cambiar") {
      t.titulo = r.parcial || r.pendientes.length ? "Te sale a cuenta cambiarte" : "Te sale a cuenta hacerlo con nosotros";
      t.cifra = "Ahorras " + cifraMes(r.balanceMes) + " al mes";
      t.sub = formatoEuros(r.balanceAno, 0) + " al año · " + formatoEuros(r.balanceTotal, 0) + " hasta acabar la hipoteca";
      t.sticky = "Ahorras " + cifraMes(r.balanceMes) + "/mes";
      if (r.parcial) {
        t.parcial = "Cambia a Te Cubrimos: " + lista(nombres(e.S)) + ". Mantén en el banco: " +
          lista(nombres(r.cotizados.filter(function (f) { return e.S.indexOf(f) < 0; }))) + ".";
      }
    } else if (r.veredicto === "banco") {
      t.titulo = "Hoy te compensa seguir con el banco";
      t.cifra = (r.cotizados.length > 1 ? "Cambiarlo todo te costaría " : "Cambiar te costaría ") + cifraMes(-r.balanceMes) + " al mes";
      t.sub = formatoEuros(-r.balanceAno, 0) + " al año. Abajo tienes, seguro a seguro, el precio con el que te compensaría.";
      t.sticky = "Mejor con el banco";
    } else {
      t.titulo = "Te sale prácticamente igual";
      t.cifra = "Diferencia: " + formatoEuros(Math.abs(r.balanceMes), 2) + " al mes";
      t.sub = "Decide por las coberturas y por quién te atiende cuando lo necesitas.";
      t.sticky = "Te sale igual";
    }
    t.explica = (e.tipoSin > r.tipoCon
      ? "Tu tipo pasaría del <b>" + formatoTipo(r.tipoCon) + "</b> al <b>" + formatoTipo(e.tipoSin) + "</b>: la cuota sube <b>" + formatoEuros(e.bonifMes, 2) + "</b> al mes. "
      : "El tipo no cambia: esos seguros no te bonifican nada. ") +
      "En seguros pagarías <b>" + formatoEuros(Math.abs(e.ahorroSegurosMes), 2) + "</b> " + (e.ahorroSegurosMes >= 0 ? "menos" : "más") + " al mes.";
    t.anuncio = t.titulo + ". " + t.cifra + ".";
    return t;
  }

  function resultadoCorto(r) {
    if (r.estado !== "resultado") return "";
    var e = r.esc, nombres = function (S) { return S.map(function (f) { return f.nombre; }); };
    if (r.veredicto === "cambiar") {
      return (r.parcial ? "me compensa cambiar " + lista(nombres(e.S)) + " y dejar " +
        lista(nombres(r.cotizados.filter(function (f) { return e.S.indexOf(f) < 0; }))) + " en el banco"
        : "me compensa cambiarme") + ": ahorraría " + cifraMes(r.balanceMes) + " al mes (" + formatoEuros(r.balanceAno, 0) + " al año)";
    }
    if (r.veredicto === "banco") return "me compensa seguir con el banco (cambiar me costaría " + cifraMes(-r.balanceMes) + " al mes)";
    return "me sale prácticamente igual";
  }

  function lineaHipoteca(r) {
    return "capital pendiente " + formatoEuros(r.capital, 0) + ", " +
      (r.modo === "cuota" ? "cuota de " + formatoEuros(r.cuotaCon, 2) + " (unas " + Math.round(r.meses) + " mensualidades)" : Math.round(r.meses) + " mensualidades") +
      ", tipo " + formatoTipo(r.tipoCon);
  }

  function lineasSeguros(r) {
    return r.filas.filter(function (f) { return f.banco !== null; }).map(function (f) {
      return f.nombre + ": banco " + enPeriodo(f.banco, r.periodo) + (f.bonif !== null ? " (bonifica " + formatoBonif(f.bonif) + ")" : "") +
        (f.nuestro !== null ? "; vosotros " + enPeriodo(f.nuestro, r.periodo) : "");
    });
  }

  function mensajeWhatsApp(r, url) {
    var l = [r.estado === "resultado" ? "Hola, he hecho la cuenta en la calculadora de la hipoteca de tecubrimos.com:"
                                      : "Hola, he usado la calculadora de la hipoteca de tecubrimos.com y me gustaría vuestro precio:"];
    if (r.capital) l.push("• Hipoteca: " + lineaHipoteca(r) + ".");
    lineasSeguros(r).forEach(function (s) { l.push("• " + s + "."); });
    if (r.estado === "resultado") l.push("Resultado: " + resultadoCorto(r) + ".", "¿Me ayudáis a revisarlo?");
    else l.push("¿Cuánto me costaría con vosotros?");
    if (url) l.push(url);
    return l.join("\n").replace(/\u00a0/g, " ");
  }

  function resumenFormulario(r) {
    var partes = ["Calculadora de la hipoteca: " + lineaHipoteca(r) + "."].concat(lineasSeguros(r).map(function (s) { return s + "."; }));
    if (r.estado === "resultado") partes.push("Resultado: " + resultadoCorto(r) + ".");
    return partes.join(" ").replace(/\u00a0/g, " ").slice(0, 600);
  }

  var api = { leerNumero: leerNumero, formatoEuros: formatoEuros, formatoEntrada: formatoEntrada, formatoPlazo: formatoPlazo,
    cuotaMensual: cuotaMensual, mesesConCuota: mesesConCuota, comparar: comparar, textos: textos, detalleSeguros: detalleSeguros,
    mensajeWhatsApp: mensajeWhatsApp, resumenFormulario: resumenFormulario };
  if (typeof module === "object" && module.exports) { module.exports = api; return; }
  if (typeof document === "undefined") return;

  /* ───────────────────────── Página ───────────────────────── */

  var form = document.getElementById("calculadora");
  if (!form) return;
  var res = document.getElementById("resultado");
  var filasSeguro = document.getElementById("c-productos");
  var plantilla = document.getElementById("t-producto");
  var botonAnadir = document.getElementById("c-anadir");
  var whatsapp = (form.getAttribute("data-whatsapp") || "").replace(/\D/g, "");
  var modo = "meses", contador = 0, ultimo = null;

  function salida(nombre) { return document.querySelector('[data-salida="' + nombre + '"]'); }
  function mostrar(el, si) { if (el) el.hidden = !si; }
  function periodo() { var p = form.querySelector('input[name="periodo"]:checked'); return p ? p.value : "ano"; }

  function actualizarUnidades() {
    var u = periodo() === "mes" ? "€/mes" : "€/año";
    filasSeguro.querySelectorAll("[data-unidad]").forEach(function (s) { s.textContent = u; });
    botonAnadir.hidden = filasSeguro.querySelectorAll(".calc-producto").length >= LIM.filas;
  }

  function anadirSeguro(nombre, banco, bonif, nuestro, enfocar) {
    contador += 1;
    var fila = plantilla.content.firstElementChild.cloneNode(true);
    fila.querySelectorAll("[data-campo]").forEach(function (caja) {
      var input = caja.querySelector("input");
      input.id = "c-" + caja.getAttribute("data-campo") + "-" + contador;
      caja.querySelector("label").setAttribute("for", input.id);
    });
    fila.querySelector('[name="p_nombre"]').value = nombre || "";
    fila.querySelector('[name="p_banco"]').value = banco || "";
    fila.querySelector('[name="p_bonif"]').value = bonif || "";
    fila.querySelector('[name="p_nuestro"]').value = nuestro || "";
    fila.querySelector(".calc-quitar").addEventListener("click", function () {
      fila.remove();
      actualizarUnidades();
      pintar();
      var otra = filasSeguro.querySelector('[name="p_nombre"]');
      (otra || botonAnadir).focus();
    });
    filasSeguro.appendChild(fila);
    actualizarUnidades();
    if (enfocar) fila.querySelector('[name="p_nombre"]').focus();
  }

  function leerFormulario() {
    var el = form.elements;
    return {
      modo: modo, capital: el.capital.value, meses: el.meses.value, cuota: el.cuota.value, tipo: el.tipo.value, periodo: periodo(),
      seguros: Array.prototype.map.call(filasSeguro.querySelectorAll(".calc-producto"), function (f) {
        return { nombre: f.querySelector('[name="p_nombre"]').value, banco: f.querySelector('[name="p_banco"]').value,
                 bonif: f.querySelector('[name="p_bonif"]').value, nuestro: f.querySelector('[name="p_nuestro"]').value };
      })
    };
  }

  function marcar(input, error, mensaje) {
    var visible = !!mensaje && input.getAttribute("data-tocado") === "1";
    error.textContent = visible ? mensaje : "";
    if (visible) input.setAttribute("aria-invalid", "true"); else input.removeAttribute("aria-invalid");
  }

  function mostrarErrores(r) {
    [["capital", "capital"], ["meses", "meses"], ["cuota", "cuota"], ["tipo", "tipo"]].forEach(function (par) {
      marcar(form.elements[par[0]], form.querySelector('[data-err="' + par[1] + '"]'), r.errores[par[1]]);
    });
    filasSeguro.querySelectorAll(".calc-producto").forEach(function (f, i) {
      ["banco", "bonif", "nuestro"].forEach(function (k) {
        var caja = f.querySelector('[data-campo="' + k + '"]');
        marcar(caja.querySelector("input"), caja.querySelector(".err"), r.errores[k + "-" + i]);
      });
    });
  }

  function enlace(d) {
    var q = new URLSearchParams();
    var num = function (texto, clase, dec) { var v = leerNumero(texto, clase); return isNaN(v) ? "" : String(Math.round(v * dec) / dec); };
    if (num(d.capital, "dinero", 100)) q.set("capital", num(d.capital, "dinero", 100));
    if (d.modo === "cuota") { if (num(d.cuota, "dinero", 100)) q.set("cuota", num(d.cuota, "dinero", 100)); }
    else if (num(d.meses, "entero", 1)) q.set("meses", num(d.meses, "entero", 1));
    if (num(d.tipo, "porcentaje", 1000)) q.set("tipo", num(d.tipo, "porcentaje", 1000));
    if (d.periodo === "mes") q.set("periodo", "mes");
    d.seguros.forEach(function (s) {
      var valores = [num(s.banco, "dinero", 100), num(s.bonif, "bonificacion", 1000), num(s.nuestro, "dinero", 100)];
      if (!valores.join("")) return;
      q.append("seguro", [String(s.nombre || "").replace(/~/g, " ").trim().slice(0, 40)].concat(valores).join("~"));
    });
    return window.location.origin + window.location.pathname + "?" + q.toString();
  }

  function pintarDetalle(items) {
    var caja = salida("detalle"), ul = caja.querySelector("ul");
    ul.textContent = "";
    items.forEach(function (it) {
      var li = document.createElement("li"), cab = document.createElement("p"), b = document.createElement("b"), et = document.createElement("span"), tx = document.createElement("p");
      b.textContent = it.nombre;
      et.textContent = it.etiqueta;
      et.className = "calc-etiqueta";
      et.setAttribute("data-tipo", it.tipo || "info");
      cab.appendChild(b); cab.appendChild(et);
      tx.textContent = it.texto;
      li.appendChild(cab); li.appendChild(tx);
      ul.appendChild(li);
    });
    mostrar(caja, items.length > 0);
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

    var aviso = salida("aviso-seguros");
    aviso.textContent = r.incompletos.length
      ? "Falta el precio del banco o la bonificación de " + lista(r.incompletos.map(function (f) { return f.nombre; })) + " (si no te bonifica nada, pon 0)."
      : "";
    mostrar(aviso, r.incompletos.length > 0);

    res.setAttribute("data-estado", r.estado);
    if (r.veredicto) res.setAttribute("data-veredicto", r.veredicto); else res.removeAttribute("data-veredicto");
    mostrar(res.querySelector('[data-bloque="vacio"]'), r.estado === "vacio");
    mostrar(res.querySelector('[data-bloque="datos"]'), r.estado !== "vacio");
    if (r.estado !== "vacio") {
      salida("titulo").textContent = t.titulo;
      salida("cifra").textContent = t.cifra;
      salida("sub").textContent = t.sub;
      var parcial = salida("parcial");
      parcial.textContent = t.parcial || "";
      mostrar(parcial, !!t.parcial);
      salida("explica").innerHTML = t.explica;
      var tabla = salida("tabla");
      if (r.estado === "resultado") {
        var e = r.esc;
        salida("tipo-con").textContent = formatoTipo(r.tipoCon);
        salida("tipo-sin").textContent = formatoTipo(e.tipoSin);
        salida("cuota-con").textContent = formatoEuros(r.cuotaCon, 2);
        salida("cuota-sin").textContent = formatoEuros(e.cuotaSin, 2);
        salida("seg-banco").textContent = formatoEuros(e.segBancoMes, 2);
        salida("seg-nuestro").textContent = formatoEuros(e.segNuevoMes, 2);
        salida("total-banco").textContent = formatoEuros(r.cuotaCon + e.segBancoMes, 2);
        salida("total-nuestro").textContent = formatoEuros(e.cuotaSin + e.segNuevoMes, 2);
      }
      mostrar(tabla, r.estado === "resultado");
      pintarDetalle(detalleSeguros(r));
      var wa = res.querySelector('[data-accion="whatsapp"]');
      if (wa && whatsapp) {
        wa.href = "https://wa.me/" + whatsapp + "?text=" + encodeURIComponent(mensajeWhatsApp(r, enlace(d)));
        wa.textContent = r.estado === "resultado" ? "Envíanoslo por WhatsApp" : "Pídenos precio por WhatsApp";
      }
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
    poner("tipo", q.get("tipo") || q.get("con"), "porcentaje");
    if (q.get("periodo") === "mes") form.querySelector('input[name="periodo"][value="mes"]').checked = true;
    var seguros = q.getAll("seguro").slice(0, LIM.filas);
    seguros.forEach(function (s) {
      var p = s.split("~");
      if (p.length === 3) p = [p[0], p[1], "", p[2]];  // enlaces sin bonificación por seguro
      var dato = function (valor, clase) { var v = leerNumero(valor, clase); return isNaN(v) ? "" : formatoEntrada(v, clase); };
      anadirSeguro((p[0] || "").slice(0, 40), dato(p[1], "dinero"), dato(p[2], "bonificacion"), dato(p[3], "dinero"));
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
  botonAnadir.addEventListener("click", function () { anadirSeguro("", "", "", "", true); pintar(); });

  var llamar = res.querySelector('[data-accion="llamar"]');
  var comentario = document.getElementById("f-comentario");
  if (comentario) comentario.addEventListener("input", function () { comentario.removeAttribute("data-auto"); });
  if (llamar) llamar.addEventListener("click", function () {
    if (!comentario || !ultimo || ultimo.r.estado === "vacio") return;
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
