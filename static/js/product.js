(() => {
  const $ = id => document.getElementById(id);
  const gallery = $('gallery');
  const imgs = JSON.parse(gallery.dataset.images);
  const name = gallery.dataset.name;
  const stage = $('stage'), track = $('track'), bar = $('holdBar'), hint = $('hint');
  const thumbs = [...document.querySelectorAll('.thumb')];

  const HOLD_MS = 450;      // appui long pour lancer le défilement
  const AUTO_TOTAL = 5000;  // durée du défilement automatique
  const AUTO_STEP = 1000;   // une image par seconde

  let i = 0, autoTimer = null, autoEnd = null, holdTimer = null, held = false, swallow = false;

  const slides = imgs.map((src, k) => {
    const im = new Image(); im.src = src; im.alt = `${name} — image ${k + 1}`; im.draggable = false;
    track.appendChild(im); return im;
  });

  function show(n) {
    n = (n + imgs.length) % imgs.length; i = n;
    slides.forEach((s, k) => { s.classList.toggle('on', k === n); s.classList.toggle('left', k < n); });
    thumbs.forEach((t, k) => t.classList.toggle('on', k === n));
    $('counter').textContent = `${n + 1} / ${imgs.length}`;
  }
  show(0);

  function startAuto() {
    stopAuto(true);
    stage.classList.remove('holding'); stage.classList.add('playing');
    hint.classList.add('gone');
    bar.style.transition = 'none'; bar.style.width = '0'; void bar.offsetWidth;
    bar.style.transition = `width ${AUTO_TOTAL}ms linear`; bar.style.width = '100%';
    autoTimer = setInterval(() => show(i + 1), AUTO_STEP);
    autoEnd = setTimeout(() => stopAuto(), AUTO_TOTAL);
  }
  function stopAuto(silent) {
    clearInterval(autoTimer); clearTimeout(autoEnd); autoTimer = autoEnd = null;
    stage.classList.remove('playing');
    if (!silent) { bar.style.transition = 'opacity .3s'; bar.style.width = '0'; }
  }

  let sx = 0, sy = 0;
  stage.addEventListener('pointerdown', e => {
    if (e.target.closest('.arrow')) return;
    held = false; swallow = false; sx = e.clientX; sy = e.clientY;
    clearTimeout(holdTimer);
    stage.classList.add('holding');
    bar.style.transition = `width ${HOLD_MS}ms linear`; bar.style.width = '12%';
    holdTimer = setTimeout(() => { held = true; startAuto(); }, HOLD_MS);
  });
  stage.addEventListener('pointermove', e => {
    if (Math.abs(e.clientX - sx) > 12 || Math.abs(e.clientY - sy) > 12) cancelHold();
  });
  function cancelHold() {
    clearTimeout(holdTimer); stage.classList.remove('holding');
    if (!autoTimer) { bar.style.transition = 'none'; bar.style.width = '0'; }
  }
  stage.addEventListener('pointerup', e => {
    const dx = e.clientX - sx;
    cancelHold();
    if (Math.abs(dx) > 50 && Math.abs(e.clientY - sy) < 80) { swallow = true; stopAuto(); show(i + (dx < 0 ? 1 : -1)); }
  });
  stage.addEventListener('pointercancel', cancelHold);
  stage.addEventListener('pointerleave', cancelHold);
  stage.addEventListener('contextmenu', e => e.preventDefault());

  stage.addEventListener('click', e => {
    if (e.target.closest('.arrow')) return;
    if (held) { held = false; return; }
    if (swallow) { swallow = false; return; }
    if (autoTimer) { stopAuto(); return; }
    openLB(i);
  });
  stage.addEventListener('keydown', e => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openLB(i); }
    if (e.key === 'ArrowRight') show(i + 1);
    if (e.key === 'ArrowLeft') show(i - 1);
  });

  $('prev').onclick = e => { e.stopPropagation(); stopAuto(); show(i - 1); };
  $('next').onclick = e => { e.stopPropagation(); stopAuto(); show(i + 1); };
  thumbs.forEach(t => t.addEventListener('click', () => { stopAuto(); show(+t.dataset.i); }));
  setTimeout(() => hint.classList.add('gone'), 9000);

  const lb = $('lb'), lbImg = $('lbImg'), lbThumbs = $('lbThumbs');
  let li = 0;
  lbThumbs.innerHTML = imgs.map((s, k) => `<button data-i="${k}" aria-label="Image ${k + 1}"><img src="${s}" alt=""></button>`).join('');
  const lbBtns = [...lbThumbs.children];

  function lbShow(n) {
    li = (n + imgs.length) % imgs.length;
    lbImg.style.animation = 'none'; void lbImg.offsetWidth; lbImg.style.animation = '';
    lbImg.src = imgs[li]; lbImg.alt = `${name} — image ${li + 1}`;
    $('lbCount').textContent = `${li + 1} / ${imgs.length}`;
    lbBtns.forEach((b, k) => b.classList.toggle('on', k === li));
  }
  function openLB(n) { stopAuto(); lb.hidden = false; document.body.style.overflow = 'hidden'; lbShow(n); }
  function closeLB() { lb.hidden = true; document.body.style.overflow = ''; show(li); }
  $('lbClose').onclick = closeLB;
  $('lbPrev').onclick = () => lbShow(li - 1);
  $('lbNext').onclick = () => lbShow(li + 1);
  lbBtns.forEach(b => b.onclick = () => lbShow(+b.dataset.i));
  lb.addEventListener('click', e => { if (e.target === lb || e.target.classList.contains('lb-stage')) closeLB(); });
  let lx = 0;
  lb.addEventListener('pointerdown', e => lx = e.clientX);
  lb.addEventListener('pointerup', e => { const d = e.clientX - lx; if (Math.abs(d) > 60) lbShow(li + (d < 0 ? 1 : -1)); });

  const modal = $('modal'), form = $('orderForm'), qty = $('qty'), total = $('total');
  const unit = +total.dataset.unit, cur = window.CURRENCY || '$';
  const fmt = v => v.toLocaleString('fr-FR').replace(/\u202f|\u00a0/g, ' ') + ' ' + cur;
  const upd = () => total.textContent = fmt(unit * +qty.value);
  const openM = () => { modal.hidden = false; document.body.style.overflow = 'hidden'; setTimeout(() => form.name.focus(), 120); };
  const closeM = () => { modal.hidden = true; document.body.style.overflow = ''; };

  document.querySelectorAll('.js-order').forEach(b => b.onclick = openM);
  $('mClose').onclick = closeM; $('mOk').onclick = closeM;
  modal.addEventListener('click', e => { if (e.target === modal) closeM(); });
  $('qMinus').onclick = () => { qty.value = Math.max(1, +qty.value - 1); upd(); };
  $('qPlus').onclick = () => { qty.value = Math.min(20, +qty.value + 1); upd(); };

  document.addEventListener('keydown', e => {
    if (!lb.hidden) {
      if (e.key === 'Escape') closeLB();
      if (e.key === 'ArrowRight') lbShow(li + 1);
      if (e.key === 'ArrowLeft') lbShow(li - 1);
    } else if (!modal.hidden && e.key === 'Escape') closeM();
  });

  const setErr = (field, msg) => {
    const f = form.elements[field]; if (!f) return;
    const wrap = f.closest('.field'); wrap.classList.toggle('err', !!msg);
    const s = wrap.querySelector('small'); if (s) s.textContent = msg || '';
  };

  form.addEventListener('submit', async e => {
    e.preventDefault();
    ['name', 'phone', 'address'].forEach(f => setErr(f, ''));
    const data = Object.fromEntries(new FormData(form));
    let bad = false;
    if (data.name.trim().length < 2) { setErr('name', 'Entrez votre nom.'); bad = true; }
    if (data.phone.replace(/\D/g, '').length < 8) { setErr('phone', 'Numéro invalide.'); bad = true; }
    if (data.address.trim().length < 3) { setErr('address', 'Indiquez une adresse.'); bad = true; }
    if (bad) return;

    const btn = $('mSubmit'); btn.disabled = true; btn.textContent = 'Envoi…';
    try {
      const r = await fetch('/api/order', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
      const j = await r.json();
      if (!j.ok) { Object.entries(j.errors || {}).forEach(([k, v]) => setErr(k, v)); return; }
      $('mRef').textContent = j.ref; $('mTotal').textContent = fmt(j.total);
      const wa = $('mWa'); if (j.whatsapp) { wa.href = j.whatsapp; wa.hidden = false; }
      $('mForm').hidden = true; $('mDone').hidden = false;
    } catch (_) {
      setErr('phone', 'Connexion impossible, réessayez.');
    } finally { btn.disabled = false; btn.textContent = 'Confirmer la commande'; }
  });
})();