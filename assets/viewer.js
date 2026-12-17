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
    mermaid.run({ querySelector: "pre.mermaid" }).catch(() => {});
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
    if (cfg.scroll) window.scrollTo(0, cfg.scroll);
    if (cfg.anchor) window.mdviewGoto(cfg.anchor);
    spy();
  });
})();
