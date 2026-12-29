// Roda dentro de cada página renderizada. Conversa com o Python via window.webkit.messageHandlers.mdview.
(() => {
  const cfg = window.__mdview || {};
  const post = (msg) => {
    try { window.webkit.messageHandlers.mdview.postMessage(JSON.stringify(msg)); } catch (e) { /* fora do app */ }
  };

  // ---- botão copiar nos blocos de código ----
  document.querySelectorAll("pre:not(.mermaid)").forEach((pre) => {
    const btn = document.createElement("button");
    btn.className = "copy";
    btn.textContent = "Copiar";
    btn.addEventListener("click", () => {
      const code = pre.querySelector("code");
      post({ type: "copy", text: (code || pre).innerText.replace(/\n$/, "") });
      btn.textContent = "Copiado!";
      setTimeout(() => (btn.textContent = "Copiar"), 1200);
    });
    pre.appendChild(btn);
  });

  // ---- onde a leitura está: linha do .md no topo da tela ----
  let wanted = null, applied = 0, ready = false, posTimer = null;
  const lineBlocks = [...document.querySelectorAll("[data-line]")]
    .map((el) => ({ el, line: Number(el.dataset.line.split("-")[0]) }));
  window.mdviewPos = () => {
    if (!ready) return null;
    if (wanted) return wanted;  // ainda no ponto restaurado
    const y = Math.round(window.scrollY);
    if (y <= 0) return { y: 0 };
    let hit = null;
    for (const b of lineBlocks) {
      const r = b.el.getBoundingClientRect();
      if (!r.height) continue;
      if (r.top > 1) break;
      hit = { line: b.line, off: -r.top / r.height, y };
    }
    return hit || { y };
  };
  const restorePos = () => {
    if (!wanted) return;
    let hit = null;
    if (wanted.line !== undefined && wanted.line !== null) {
      for (const b of lineBlocks) {
        if (b.line <= wanted.line && (!hit || b.line >= hit.line) && b.el.getBoundingClientRect().height) hit = b;
      }
    }
    if (hit) {
      const r = hit.el.getBoundingClientRect();
      window.scrollTo(0, window.scrollY + r.top + (hit.line === wanted.line ? (wanted.off || 0) * r.height : 0));
    } else {
      window.scrollTo(0, wanted.y || 0);
    }
    applied = window.scrollY;
  };
  const trackPos = () => {
    if (wanted && Math.abs(window.scrollY - applied) > 2) wanted = null;  // o usuário rolou
    if (!ready || posTimer) return;
    posTimer = setTimeout(() => {
      posTimer = null;
      post({ type: "pos", page: cfg.page, pos: window.mdviewPos() });
    }, 150);
  };
  if (!cfg.present) {
    window.addEventListener("scroll", trackPos, { passive: true });
    window.addEventListener("resize", restorePos);  // aba em segundo plano só ganha a largura certa ao aparecer
  }

  // ---- fórmulas (KaTeX) ----
  if (window.katex) {
    document.querySelectorAll(".math").forEach((el) => {
      try {
        katex.render(el.textContent.trim(), el, { displayMode: el.classList.contains("block"), throwOnError: false });
      } catch (e) { /* mantém o texto cru */ }
    });
  }

  // ---- diagramas (Mermaid) ----
  if (window.mermaid) {
    const dark = cfg.theme === "dark" ||
      (cfg.theme !== "light" && window.matchMedia("(prefers-color-scheme: dark)").matches);
    mermaid.initialize({ startOnLoad: false, theme: dark ? "dark" : "default", securityLevel: "strict" });
    mermaid.run({ querySelector: "pre.mermaid" }).catch(() => {}).then(() => restorePos());
  }

  // ---- marcas do git: trechos alterados desde o último commit ----
  if (Array.isArray(cfg.git) && cfg.git.length) {
    const blocks = [...document.querySelectorAll("[data-line]")].map((el) => {
      const [s, e] = el.dataset.line.split("-").map(Number);
      return { el, s, e };
    });
    const mark = (hits, cls) => {
      // só o bloco mais interno: evita uma barra no <ul> e outra no <li>
      hits.filter((h) => !hits.some((o) => o !== h && h.el.contains(o.el)))
        .forEach((h) => h.el.classList.add(cls));
    };
    for (const [kind, s, e] of cfg.git) {
      if (kind === "del") {
        // primeiro bloco depois do trecho removido; entre os que começam na mesma linha, o mais interno
        const depth = (el) => { let d = 0; for (let p = el.parentElement; p; p = p.parentElement) if (p.dataset && p.dataset.line) d++; return d; };
        const after = blocks.filter((b) => b.s >= s).sort((a, b) => a.s - b.s || depth(b.el) - depth(a.el));
        if (after.length) after[0].el.classList.add("git-del");
      } else {
        mark(blocks.filter((b) => b.s < e && b.e > s), kind === "add" ? "git-add" : "git-mod");
      }
    }
  }

  // ---- mudanças feitas no arquivo com ele aberto ----
  let liveStops = [], liveAt = 0;
  const liveClasses = ["live-add", "live-mod", "live-del", "live-end", "live-at"];
  const livePost = () => post({ type: "live", page: cfg.page, n: liveStops.length, at: liveAt });
  if (Array.isArray(cfg.live) && cfg.live.length) {
    const blocks = [...document.querySelectorAll("[data-line]")].map((el) => {
      const [s, e] = el.dataset.line.split("-").map(Number);
      return { el, s, e };
    });
    for (const [kind, s, e, removed] of cfg.live) {
      let hits;
      if (kind === "del") {
        const next = blocks.filter((b) => b.s >= s).sort((a, b) => a.s - b.s)[0];
        const target = next || blocks[blocks.length - 1];
        hits = target ? [target] : [];
        if (!next && target) target.el.classList.add("live-end");
      } else {
        hits = blocks.filter((b) => b.s < e && b.e > s);
        hits = hits.filter((h) => !hits.some((o) => o !== h && h.el.contains(o.el)));
      }
      hits.forEach((h) => h.el.classList.add("live-" + kind));
      if (hits.length) {
        if (removed) hits[0].el.title = "Antes: " + removed;
        liveStops.push(hits[0].el);
      }
    }
    livePost();
  }
  window.mdviewLiveGo = (delta) => {
    if (!liveStops.length) return;
    // o primeiro pulo parte do que está na tela; os seguintes, da mudança atual
    if (!liveAt) {
      const i = liveStops.findIndex((el) => el.getBoundingClientRect().bottom > 0);
      liveAt = delta > 0 ? (i < 0 ? 1 : i + 1) : (i < 0 ? liveStops.length : i || liveStops.length);
    } else {
      liveAt = (liveAt - 1 + delta + liveStops.length) % liveStops.length + 1;
    }
    document.querySelectorAll(".live-at").forEach((el) => el.classList.remove("live-at"));
    const el = liveStops[liveAt - 1];
    el.classList.add("live-at");
    el.scrollIntoView({ block: el.offsetHeight > window.innerHeight * .8 ? "start" : "center" });
    livePost();
  };
  window.mdviewLiveClear = () => {
    document.querySelectorAll(".live-add, .live-mod, .live-del").forEach((el) => {
      el.classList.remove(...liveClasses);
      if (el.title.startsWith("Antes: ")) el.removeAttribute("title");
    });
    liveStops = [];
    liveAt = 0;
  };

  // ---- checklists: clicar salva no arquivo ----
  document.querySelectorAll("input.task-list-item-checkbox").forEach((box) => {
    const li = box.closest("li[data-line]");
    if (box.closest(".embed")) { box.disabled = true; return; }  // a tarefa é de outra nota
    if (cfg.readonly || !li || cfg.present) { box.disabled = true; return; }
    box.title = "Clique para marcar/desmarcar (salva no arquivo)";
    box.addEventListener("change", () => {
      post({ type: "task", line: Number(li.dataset.line.split("-")[0]), checked: box.checked });
    });
  });

  // ---- tabelas: ordenar pelo título, filtrar e copiar CSV ----
  const fold = (t) => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const cellText = (c) => c.innerText.trim();
  const sortValue = (t) => {
    const s = t.replace(/[R$€%\s]/g, "");
    const br = /^-?\d{1,3}(\.\d{3})*(,\d+)?$/.test(s) || /^-?\d+,\d+$/.test(s);
    const n = Number(br ? s.replace(/\./g, "").replace(",", ".") : s);
    if (s !== "" && !isNaN(n)) return n;
    const d = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(t);  // 17/12/2026
    if (d) return Number(d[3] + d[2] + d[1]);
    return null;
  };
  const csvCell = (t) => (/[",;\n]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t);
  if (!cfg.present) document.querySelectorAll("table:not(.frontmatter)").forEach((table) => {
    const head = table.tHead && table.tHead.rows[0];
    const body = table.tBodies[0];
    if (!head || !body || !body.rows.length) return;
    const wrap = document.createElement("div");
    wrap.className = "table-wrap";
    table.parentNode.insertBefore(wrap, table);
    wrap.appendChild(table);
    const tools = document.createElement("div");
    tools.className = "table-tools";
    const filter = document.createElement("input");
    filter.type = "search";
    filter.placeholder = "Filtrar linhas…";
    const csv = document.createElement("button");
    csv.textContent = "Copiar CSV";
    const info = document.createElement("span");
    tools.append(filter, csv, info);
    wrap.insertBefore(tools, table);
    const rows = [...body.rows];
    filter.addEventListener("input", () => {
      const q = fold(filter.value.trim());
      let shown = 0;
      rows.forEach((r) => {
        const ok = !q || fold(r.innerText).includes(q);
        r.style.display = ok ? "" : "none";
        shown += ok;
      });
      info.textContent = q ? `${shown} de ${rows.length}` : "";
    });
    csv.addEventListener("click", () => {
      const visible = rows.filter((r) => r.style.display !== "none");
      const lines = [head, ...visible].map((r) => [...r.cells].map((c) => csvCell(cellText(c))).join(","));
      post({ type: "copy", text: lines.join("\n"), flash: `CSV copiado (${visible.length} linhas)` });
    });
    [...head.cells].forEach((th, col) => {
      th.classList.add("sortable");
      th.title = "Clique para ordenar";
      th.addEventListener("click", () => {
        const dir = th.dataset.sort === "asc" ? "desc" : "asc";
        [...head.cells].forEach((h) => delete h.dataset.sort);
        th.dataset.sort = dir;
        const vals = rows.map((r) => cellText(r.cells[col] || r.cells[0]));
        const numeric = vals.every((v) => v === "" || sortValue(v) !== null);
        const order = rows.map((r, i) => i).sort((a, b) => {
          let x = vals[a], y = vals[b], c;
          if (numeric) c = (sortValue(x) ?? -Infinity) - (sortValue(y) ?? -Infinity);
          else c = x.localeCompare(y, "pt-BR", { numeric: true, sensitivity: "base" });
          return (dir === "asc" ? c : -c) || a - b;
        });
        order.forEach((i) => body.appendChild(rows[i]));
      });
    });
  });

  // ---- destaques pessoais (guardados fora do .md) ----
  const SKIP = "script, style, .copy, .table-tools, .katex-mathml, svg, pre.mermaid, .hl-pop, .preview, .frontmatter";
  const textIndex = () => {
    const nodes = [];
    let text = "";
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
      acceptNode: (n) => (n.parentElement && n.parentElement.closest(SKIP) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT),
    });
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      nodes.push({ node: n, start: text.length });
      text += n.nodeValue;
    }
    return { nodes, text };
  };
  const offsetOf = (idx, node, off) => {
    const hit = idx.nodes.find((x) => x.node === node);
    return hit ? hit.start + off : -1;
  };
  const wrapRange = (start, end, id) => {
    const idx = textIndex();
    let first = true;
    for (const { node, start: s } of idx.nodes) {
      const e = s + node.nodeValue.length;
      if (e <= start || s >= end) continue;
      let n = node;
      const a = Math.max(start, s) - s, b = Math.min(end, e) - s;
      if (b < n.nodeValue.length) n.splitText(b);
      if (a > 0) n = n.splitText(a);
      if (!n.nodeValue.trim()) continue;
      const mark = document.createElement("mark");
      mark.className = "user-hl";
      mark.dataset.hl = id;
      if (first) { mark.id = "hl-" + id; first = false; }
      n.parentNode.insertBefore(mark, n);
      mark.appendChild(n);
    }
  };
  const locate = (h, text) => {
    // a ocorrência cujo contexto (antes/depois) mais combina com o que foi salvo
    let best = -1, bestScore = -1;
    for (let i = text.indexOf(h.text); i >= 0; i = text.indexOf(h.text, i + 1)) {
      const pre = text.slice(Math.max(0, i - (h.prefix || "").length), i);
      const suf = text.slice(i + h.text.length, i + h.text.length + (h.suffix || "").length);
      const score = (pre === h.prefix ? 2 : 0) + (suf === h.suffix ? 2 : 0) +
        (h.prefix && pre.endsWith(h.prefix.slice(-8)) ? 1 : 0) + (h.suffix && suf.startsWith(h.suffix.slice(0, 8)) ? 1 : 0);
      if (score > bestScore) { best = i; bestScore = score; }
    }
    return best;
  };
  const pop = document.createElement("button");
  pop.className = "hl-pop";
  const hidePop = () => { pop.remove(); pop.onclick = null; };
  const showPop = (label, rect, onclick) => {
    pop.textContent = label;
    pop.style.left = `${window.scrollX + rect.left + rect.width / 2}px`;
    pop.style.top = `${window.scrollY + rect.top - 38}px`;
    pop.onclick = (ev) => { ev.preventDefault(); ev.stopPropagation(); onclick(); hidePop(); };
    document.body.appendChild(pop);
  };
  if (Array.isArray(cfg.highlights) && !cfg.present) {
    const idx = textIndex();
    for (const h of cfg.highlights) {
      const i = locate(h, idx.text);
      if (i >= 0) wrapRange(i, i + h.text.length, h.id);
    }
    pop.addEventListener("mousedown", (ev) => ev.preventDefault());  // não perde a seleção
    document.addEventListener("mouseup", (ev) => {
      if (ev.target === pop) return;
      setTimeout(() => {
        const sel = getSelection();
        const mark = ev.target.closest && ev.target.closest("mark.user-hl");
        if (sel.isCollapsed && mark) {
          showPop("Remover destaque", mark.getBoundingClientRect(), () => {
            const id = mark.dataset.hl;
            document.querySelectorAll(`mark.user-hl[data-hl="${id}"]`).forEach((m) => {
              m.replaceWith(...m.childNodes);
            });
            document.body.normalize();
            post({ type: "hl-remove", id });
          });
          return;
        }
        if (sel.isCollapsed || !sel.rangeCount || !sel.toString().trim()) { hidePop(); return; }
        const range = sel.getRangeAt(0);
        const startEl = range.startContainer.nodeType === 1 ? range.startContainer : range.startContainer.parentElement;
        if (startEl && startEl.closest(SKIP)) { hidePop(); return; }
        showPop("Destacar", range.getBoundingClientRect(), () => {
          const ix = textIndex();
          let s = offsetOf(ix, range.startContainer, range.startOffset);
          let e = offsetOf(ix, range.endContainer, range.endOffset);
          if (s < 0 || e < 0) {  // seleção começou/terminou num elemento: usa o texto selecionado
            const t = sel.toString();
            s = ix.text.indexOf(t);
            e = s + t.length;
          }
          if (s < 0 || e <= s) return;
          const text = ix.text.slice(s, e);
          const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
          wrapRange(s, e, id);
          sel.removeAllRanges();
          post({ type: "hl-add", id, text, prefix: ix.text.slice(Math.max(0, s - 40), s),
                 suffix: ix.text.slice(e, e + 40) });
        });
      }, 0);
    });
    document.addEventListener("mousedown", (ev) => { if (ev.target !== pop) hidePop(); });
  }

  // ---- ler em voz alta: blocos de texto e o que está sendo lido ----
  window.mdviewSpeechBlocks = () => {
    document.querySelectorAll("[data-speak]").forEach((e) => e.removeAttribute("data-speak"));
    const sel = getSelection();
    const anchor = !sel.isCollapsed && sel.anchorNode ?
      (sel.anchorNode.nodeType === 1 ? sel.anchorNode : sel.anchorNode.parentElement) : null;
    const all = [...document.body.querySelectorAll("h1, h2, h3, h4, h5, h6, p, li, dt, dd, th, td, figcaption")]
      .filter((el) => !el.closest("pre, .frontmatter, .table-tools, .footnotes, .lightbox, .preview") &&
        !el.querySelector("p, li, h1, h2, h3, h4, h5, h6, dt, dd"));
    let start = 0;
    if (anchor) {
      const i = all.findIndex((el) => el.contains(anchor) || el === anchor);
      if (i >= 0) start = i;
    } else {
      const i = all.findIndex((el) => el.getBoundingClientRect().bottom > 0);
      if (i >= 0) start = i;
    }
    const texts = [];
    all.slice(start).forEach((el) => {
      const c = el.cloneNode(true);
      c.querySelectorAll(".katex, .copy, sup.footnote-ref, input").forEach((x) => x.remove());
      const t = c.textContent.replace(/\s+/g, " ").trim();
      if (!t) return;
      el.dataset.speak = texts.length;
      texts.push(t);
    });
    return JSON.stringify(texts);
  };
  window.mdviewSpeakAt = (i) => {
    document.querySelectorAll(".speaking").forEach((e) => e.classList.remove("speaking"));
    const el = i === null ? null : document.querySelector(`[data-speak="${i}"]`);
    if (el) {
      el.classList.add("speaking");
      const r = el.getBoundingClientRect();
      if (r.top < 60 || r.bottom > window.innerHeight - 60) el.scrollIntoView({ block: "center", behavior: "smooth" });
    }
  };

  // ---- [[link]] vermelho: criar a nota ----
  document.addEventListener("click", (ev) => {
    const a = ev.target.closest && ev.target.closest("a[data-new]");
    if (!a || cfg.present) return;
    ev.preventDefault();
    post({ type: "new-note", name: a.dataset.new,
           where: ev.ctrlKey && ev.shiftKey ? "side" : ev.ctrlKey ? "tab" : "here" });
  });

  // ---- prévia ao parar o mouse num link para outra nota ou numa nota de rodapé ----
  if (cfg.preview && !cfg.present) {
    const box = document.createElement("div");
    box.className = "preview";
    let link = null, showTimer = null, hideTimer = null, token = 0;
    const hide = () => {
      clearTimeout(showTimer);
      clearTimeout(hideTimer);
      hideTimer = null;
      link = null;
      token += 1;  // uma resposta atrasada do app não abre mais nada
      box.remove();
    };
    const place = () => {
      const r = link.getBoundingClientRect();
      box.style.visibility = "hidden";
      document.body.appendChild(box);
      const w = box.offsetWidth, h = box.offsetHeight;
      const below = r.bottom + 6 + h <= window.innerHeight || r.top < window.innerHeight / 2;
      box.style.left = `${Math.max(8, Math.min(r.left, window.innerWidth - w - 8))}px`;
      box.style.top = below ? `${r.bottom + 6}px` : `${Math.max(8, r.top - h - 6)}px`;
      box.style.visibility = "";
      box.scrollTop = 0;
    };
    const fill = (title, body) => {
      box.innerHTML = body;  // scripts do .md não rodam: a CSP da página só aceita os do app
      box.querySelectorAll("input").forEach((i) => (i.disabled = true));
      box.querySelectorAll("pre.mermaid").forEach((p) => (p.textContent = "[diagrama]"));
      if (window.katex) box.querySelectorAll(".math").forEach((el) => {
        if (!el.querySelector(".katex")) try {
          katex.render(el.textContent.trim(), el, { displayMode: el.classList.contains("block"), throwOnError: false });
        } catch (e) { /* mantém o texto cru */ }
      });
      if (title) {
        const t = document.createElement("div");
        t.className = "embed-title";
        t.textContent = title;
        box.prepend(t);
      }
      place();
    };
    window.mdviewPreview = (id, title, body) => { if (id === token && link) fill(title, body); };
    const ask = () => {
      const href = link.getAttribute("href") || "";
      if (link.closest(".footnote-ref")) {
        const note = document.getElementById(decodeURIComponent(href.slice(1)));
        if (!note) return;
        const c = note.cloneNode(true);
        c.querySelectorAll(".footnote-backref, .copy").forEach((e) => e.remove());
        c.querySelectorAll("[id]").forEach((e) => e.removeAttribute("id"));
        fill("", c.innerHTML);
      } else {
        post({ type: "preview", id: token, href: link.href });
      }
    };
    const wants = (a) => {
      const href = a.getAttribute("href") || "";
      if (a.closest(".footnote-ref")) return href.startsWith("#");
      return a.protocol === "file:" && !a.classList.contains("footnote-backref") &&
        (/\.(md|markdown|mdown|mkd)$/i.test(a.pathname) || href.startsWith("#"));
    };
    document.addEventListener("mouseover", (ev) => {
      if (box.contains(ev.target)) { clearTimeout(hideTimer); hideTimer = null; return; }
      const a = ev.target.closest && ev.target.closest("a[href]");
      if (a && a === link) { clearTimeout(hideTimer); hideTimer = null; return; }
      if (a && wants(a)) {
        hide();
        link = a;
        showTimer = setTimeout(ask, 350);
      } else if (link && !hideTimer) {
        hideTimer = setTimeout(hide, 220);  // dá tempo de levar o mouse até a prévia
      }
    });
    document.documentElement.addEventListener("mouseleave", () => { if (link && !hideTimer) hideTimer = setTimeout(hide, 220); });
    document.addEventListener("mousedown", (ev) => { if (!box.contains(ev.target)) hide(); });
    document.addEventListener("keydown", hide);
    window.addEventListener("scroll", hide, { passive: true });
  }

  // ---- imagens: clique amplia ----
  document.addEventListener("click", (ev) => {
    const img = ev.target.closest("img");
    if (!img || img.closest("a") || img.closest(".lightbox") || cfg.present) return;
    const box = document.createElement("div");
    box.className = "lightbox";
    const big = document.createElement("img");
    big.src = img.src;
    box.appendChild(big);
    big.addEventListener("click", (e) => { e.stopPropagation(); box.classList.toggle("natural"); });
    box.addEventListener("click", () => box.remove());
    document.body.appendChild(box);
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") document.querySelectorAll(".lightbox").forEach((b) => b.remove());
  });

  // ---- sumário (qual seção está visível) e rolagem sincronizada ----
  const heads = [...document.querySelectorAll("h1[id], h2[id], h3[id], h4[id], h5[id], h6[id]")];
  let current, ticking = false, ignoreScroll = false;
  const spy = () => {
    ticking = false;
    let id = null;
    for (const h of heads) {
      if (h.getBoundingClientRect().top <= 100) id = h.id; else break;
    }
    if (id === null && heads.length) id = heads[0].id;
    if (id !== current) { current = id; post({ type: "spy", id }); }
    if (!ignoreScroll) {
      const max = document.documentElement.scrollHeight - window.innerHeight;
      post({ type: "scroll", ratio: max > 0 ? window.scrollY / max : 0 });
    }
  };
  if (!cfg.present) {
    window.addEventListener("scroll", () => {
      if (!ticking) { ticking = true; requestAnimationFrame(spy); }
    }, { passive: true });
  }

  window.mdviewSetScrollRatio = (ratio) => {
    ignoreScroll = true;
    const max = document.documentElement.scrollHeight - window.innerHeight;
    window.scrollTo(0, ratio * max);
    clearTimeout(window.__mdviewIgnore);
    window.__mdviewIgnore = setTimeout(() => (ignoreScroll = false), 150);
  };

  window.mdviewGoto = (id) => {
    const el = document.getElementById(id);
    if (el) el.scrollIntoView({ block: "start" });
  };

  // ---- ir para uma linha do .md (painel de tarefas) ----
  window.mdviewFocusLine = (line) => {
    let hit = null;
    for (const b of lineBlocks) if (b.line <= line && (!hit || b.line >= hit.line)) hit = b;
    if (!hit) return;
    wanted = null;
    hit.el.scrollIntoView({ block: hit.el.offsetHeight > window.innerHeight * .8 ? "start" : "center" });
    hit.el.classList.remove("focus-line");
    void hit.el.offsetWidth;  // reinicia a animação
    hit.el.classList.add("focus-line");
  };

  // ---- modo apresentação ----
  if (cfg.present) {
    const slides = [...document.querySelectorAll(".slide")];
    const counter = document.createElement("div");
    counter.className = "slide-counter";
    document.body.appendChild(counter);
    let i = 0;
    const show = (n) => {
      i = Math.max(0, Math.min(slides.length - 1, n));
      slides.forEach((s, k) => s.classList.toggle("active", k === i));
      slides[i].scrollTop = 0;
      counter.textContent = `${i + 1} / ${slides.length}`;
    };
    document.addEventListener("keydown", (ev) => {
      const next = ["ArrowRight", "ArrowDown", "PageDown", " ", "Enter", "l"];
      const prev = ["ArrowLeft", "ArrowUp", "PageUp", "Backspace", "h"];
      if (next.includes(ev.key)) show(i + 1);
      else if (prev.includes(ev.key)) show(i - 1);
      else if (ev.key === "Home") show(0);
      else if (ev.key === "End") show(slides.length - 1);
      else if (ev.key === "Escape" || ev.key === "q") post({ type: "exit" });
      else return;
      ev.preventDefault();
    });
    document.addEventListener("click", (ev) => {
      if (ev.target.closest("a, button, pre")) return;
      show(ev.clientX < window.innerWidth / 3 ? i - 1 : i + 1);
    });
    show(cfg.slide || 0);
  }

  window.addEventListener("load", () => {
    ready = true;
    if (Number.isInteger(cfg.focus)) window.mdviewFocusLine(cfg.focus);
    else if (cfg.pos && !cfg.anchor) { wanted = cfg.pos; restorePos(); }
    if (cfg.anchor) window.mdviewGoto(cfg.anchor);
    spy();
  });
})();
