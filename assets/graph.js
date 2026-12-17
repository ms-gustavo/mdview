// Grafo das notas: simulação de forças num <canvas>, sem bibliotecas. Dados em window.__mdview.graph.
(() => {
  const post = (msg) => {
    try { window.webkit.messageHandlers.mdview.postMessage(JSON.stringify(msg)); } catch (e) { /* fora do app */ }
  };
  const data = (window.__mdview || {}).graph || { nodes: [], links: [] };
  const canvas = document.getElementById("graph");
  const hud = document.getElementById("hud");
  const ctx = canvas.getContext("2d");
  const css = getComputedStyle(document.documentElement);
  const color = (v, d) => (css.getPropertyValue(v) || d).trim();
  const C = { fg: color("--fg", "#222"), muted: color("--muted", "#888"), border: color("--border", "#ccc"),
              link: color("--link", "#0969da"), accent: color("--important", "#8250df"), bg: color("--bg", "#fff"),
              missing: color("--caution", "#d1242f") };

  const nodes = data.nodes.map((n, i) => {
    const a = i * 2.399963, r = 12 * Math.sqrt(i + 1);  // espiral: começa espalhado e sem sobreposição
    return { ...n, x: Math.cos(a) * r, y: Math.sin(a) * r, vx: 0, vy: 0, nb: new Set() };
  });
  const byPath = new Map(nodes.map((n) => [n.path, n]));
  const links = data.links.map(([s, t]) => ({ s: nodes[s], t: nodes[t] })).filter((l) => l.s && l.t);
  links.forEach((l) => { l.s.nb.add(l.t); l.t.nb.add(l.s); });
  nodes.forEach((n) => (n.r = 4 + Math.min(10, Math.sqrt(n.nb.size) * 2.2)));

  let W = 0, H = 0, dpr = 1;
  let view = { x: 0, y: 0, k: 1 };
  const resize = () => {
    dpr = window.devicePixelRatio || 1;
    W = window.innerWidth; H = window.innerHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    canvas.style.width = W + "px"; canvas.style.height = H + "px";
    draw();
  };

  // ---- simulação ----
  let alpha = 1;
  const CELL = 90;
  const tick = () => {
    const grid = new Map();
    for (const n of nodes) {
      const key = Math.floor(n.x / CELL) + "," + Math.floor(n.y / CELL);
      (grid.get(key) || grid.set(key, []).get(key)).push(n);
    }
    for (const n of nodes) {
      const cx = Math.floor(n.x / CELL), cy = Math.floor(n.y / CELL);
      for (let dx = -2; dx <= 2; dx++) for (let dy = -2; dy <= 2; dy++) {
        const cell = grid.get((cx + dx) + "," + (cy + dy));
        if (!cell) continue;
        for (const m of cell) {
          if (m === n) continue;
          let x = n.x - m.x, y = n.y - m.y, d2 = x * x + y * y;
          if (d2 < 0.01) { x = Math.random() - 0.5; y = Math.random() - 0.5; d2 = 0.5; }
          const f = Math.min(8, 900 / d2) * alpha;
          n.vx += x * f / Math.sqrt(d2); n.vy += y * f / Math.sqrt(d2);
        }
      }
      n.vx -= n.x * 0.004 * alpha; n.vy -= n.y * 0.004 * alpha;  // gravidade fraca pro centro
    }
    for (const l of links) {
      const x = l.t.x - l.s.x, y = l.t.y - l.s.y, d = Math.sqrt(x * x + y * y) || 1;
      const f = (d - 70) * 0.03 * alpha;
      l.s.vx += x / d * f; l.s.vy += y / d * f; l.t.vx -= x / d * f; l.t.vy -= y / d * f;
    }
    for (const n of nodes) {
      if (n === dragging) { n.vx = n.vy = 0; continue; }
      n.vx *= 0.6; n.vy *= 0.6;
      n.x += n.vx; n.y += n.vy;
    }
    alpha = Math.max(0, alpha * 0.985 - 0.0005);
  };

  // ---- desenho ----
  let hover = null, dragging = null;
  const current = () => nodes.find((n) => n.current);
  const draw = () => {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    ctx.translate(W / 2 + view.x, H / 2 + view.y);
    ctx.scale(view.k, view.k);
    const focus = hover || null;
    ctx.lineWidth = 1 / view.k;
    for (const l of links) {
      const on = focus && (l.s === focus || l.t === focus);
      ctx.strokeStyle = on ? C.link : C.border;
      ctx.globalAlpha = focus && !on ? 0.25 : 0.9;
      ctx.beginPath(); ctx.moveTo(l.s.x, l.s.y); ctx.lineTo(l.t.x, l.t.y); ctx.stroke();
    }
    for (const n of nodes) {
      const near = !focus || n === focus || focus.nb.has(n);
      ctx.globalAlpha = near ? 1 : 0.25;
      ctx.fillStyle = n.current ? C.accent : n === focus ? C.link : n.nb.size ? C.muted : C.border;
      ctx.beginPath(); ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2); ctx.fill();
      if (n.current) { ctx.strokeStyle = C.accent; ctx.lineWidth = 2 / view.k; ctx.beginPath(); ctx.arc(n.x, n.y, n.r + 4, 0, Math.PI * 2); ctx.stroke(); ctx.lineWidth = 1 / view.k; }
    }
    ctx.font = `${12 / Math.max(view.k, 0.6)}px Ubuntu, Cantarell, sans-serif`;
    ctx.textAlign = "center";
    for (const n of nodes) {
      const show = n === focus || n.current || (focus && focus.nb.has(n)) || view.k > 1.3 || (nodes.length < 60 && !focus) || n.nb.size >= 6;
      if (!show) continue;
      ctx.globalAlpha = !focus || n === focus || focus.nb.has(n) ? 1 : 0.3;
      ctx.fillStyle = C.fg;
      ctx.fillText(n.label, n.x, n.y + n.r + 13 / Math.max(view.k, 0.6));
    }
    ctx.globalAlpha = 1;
  };
  const loop = () => {
    if (alpha > 0.002) { tick(); draw(); }
    requestAnimationFrame(loop);
  };

  // ---- mouse ----
  const toWorld = (ev) => ({ x: (ev.clientX - W / 2 - view.x) / view.k, y: (ev.clientY - H / 2 - view.y) / view.k });
  const hit = (ev) => {
    const p = toWorld(ev);
    let best = null, bd = Infinity;
    for (const n of nodes) {
      const d = Math.hypot(n.x - p.x, n.y - p.y);
      if (d < n.r + 5 / view.k && d < bd) { best = n; bd = d; }
    }
    return best;
  };
  let down = null, moved = false;
  canvas.addEventListener("mousedown", (ev) => {
    down = { x: ev.clientX, y: ev.clientY, vx: view.x, vy: view.y };
    moved = false;
    dragging = hit(ev);
  });
  window.addEventListener("mousemove", (ev) => {
    if (down) {
      if (Math.hypot(ev.clientX - down.x, ev.clientY - down.y) > 3) moved = true;
      if (dragging) { const p = toWorld(ev); dragging.x = p.x; dragging.y = p.y; alpha = Math.max(alpha, 0.3); }
      else { view.x = down.vx + ev.clientX - down.x; view.y = down.vy + ev.clientY - down.y; }
      draw();
      return;
    }
    const h = hit(ev);
    if (h !== hover) {
      hover = h;
      canvas.style.cursor = h ? "pointer" : "grab";
      hud.textContent = h ? `${h.rel}  ·  ${h.nb.size} ligaç${h.nb.size === 1 ? "ão" : "ões"}` : hud.dataset.idle;
      draw();
    }
  });
  window.addEventListener("mouseup", (ev) => {
    if (down && !moved && dragging) post({ type: "open", path: dragging.path, tab: ev.ctrlKey || ev.button === 1 });
    down = null; dragging = null;
  });
  canvas.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    const k = Math.max(0.15, Math.min(5, view.k * Math.exp(-ev.deltaY * 0.0015)));
    const mx = ev.clientX - W / 2, my = ev.clientY - H / 2;
    view.x = mx - (mx - view.x) * k / view.k;
    view.y = my - (my - view.y) * k / view.k;
    view.k = k;
    draw();
  }, { passive: false });

  window.mdviewGraphCurrent = (path) => {
    nodes.forEach((n) => (n.current = n.path === path));
    draw();
  };
  window.mdviewGraphCenter = () => {
    const c = current();
    if (c) { view.x = -c.x * view.k; view.y = -c.y * view.k; draw(); }
  };

  hud.dataset.idle = `${nodes.length} notas · ${links.length} ligações  ·  roda do mouse: zoom · arraste para mover · clique abre a nota`;
  hud.textContent = hud.dataset.idle;
  window.addEventListener("resize", resize);
  resize();
  for (let i = 0; i < 120 && nodes.length < 1500; i++) tick();  // já abre quase assentado
  // enquadra tudo
  if (nodes.length) {
    const xs = nodes.map((n) => n.x), ys = nodes.map((n) => n.y);
    const w = Math.max(...xs) - Math.min(...xs) + 120, h = Math.max(...ys) - Math.min(...ys) + 120;
    view.k = Math.max(0.2, Math.min(1.6, Math.min(W / w, H / h)));
    view.x = -(Math.max(...xs) + Math.min(...xs)) / 2 * view.k;
    view.y = -(Math.max(...ys) + Math.min(...ys)) / 2 * view.k;
  }
  draw();
  loop();
})();
