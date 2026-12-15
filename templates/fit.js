// Ajusta el tamaño del texto para que todo quepa en la pieza sin desbordar.
// Escala a la vez todos los elementos [data-fit] dentro de .main.
(function () {
  function overflowing(main, els) {
    if (main.scrollHeight > main.clientHeight + 1) return true;
    for (const el of els) {
      if (el.scrollWidth > el.clientWidth + 1) return true;
    }
    return false;
  }

  function fit() {
    const main = document.querySelector('.main');
    if (!main) return true;
    const els = Array.from(main.querySelectorAll('[data-fit]'));
    if (!els.length) return !overflowing(main, []);
    const base = els.map(el => parseFloat(getComputedStyle(el).fontSize));
    const apply = s => els.forEach((el, i) => { el.style.fontSize = (base[i] * s) + 'px'; });
    if (!overflowing(main, els)) return true;
    let lo = 0.45, hi = 1.0, best = lo;
    for (let k = 0; k < 18; k++) {
      const mid = (lo + hi) / 2;
      apply(mid);
      if (overflowing(main, els)) { hi = mid; } else { best = mid; lo = mid; }
    }
    apply(best);
    return !overflowing(main, els);
  }

  // Con vídeo de fondo, el degradado de tinta empieza justo encima del texto (sea alto o bajo)
  function scrim() {
    if (!document.body.classList.contains('bg-video')) return;
    const main = document.querySelector('.main');
    if (!main || !main.firstElementChild) return;
    const h = document.documentElement.clientHeight || window.innerHeight;
    const top = main.firstElementChild.getBoundingClientRect().top;
    const pct = Math.max(30, Math.min(64, (top / h) * 100));
    document.body.style.setProperty('--texto', pct.toFixed(1) + '%');
  }

  function done() {
    let ok = true;
    try { ok = fit(); } catch (e) { ok = false; console.error(e); }
    try { scrim(); } catch (e) { console.error(e); }
    document.body.setAttribute('data-overflow', ok ? '0' : '1');
    document.body.setAttribute('data-ready', '1');
  }

  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(() => requestAnimationFrame(done));
  } else {
    window.addEventListener('load', done);
  }
})();
