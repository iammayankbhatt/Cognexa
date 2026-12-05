// Demo-video overlay, injected into every page by demo/record.mjs (Playwright addInitScript).
// WHERE chip (top-left), WHAT caption (bottom centre, moves to the top when it would cover the
// highlighted element), MODE chip (top-right), a glowing highlight that tracks one element
// ([data-cgx-target]), a visible cursor dot, and a full-screen curtain for account switches.
// Colours are the Neon Noir theme tokens. State is kept in sessionStorage so it survives
// navigations. Never interacts with the page (pointer-events: none).
(() => {
  if (window.__cgx) return;
  const KEY = "__cgx_state";
  let state = { where: "", what: "", mode: "", label: "", curtain: "" };
  try {
    state = { ...state, ...JSON.parse(sessionStorage.getItem(KEY) || "{}") };
  } catch {}
  const save = () => {
    try {
      sessionStorage.setItem(KEY, JSON.stringify(state));
    } catch {}
  };

  const CSS = `
    :host { all: initial; }
    * { box-sizing: border-box; }
    .root { position: fixed; inset: 0; pointer-events: none; z-index: 2147483647;
      font-family: var(--font-geist-sans, "Geist"), "Inter", "Segoe UI", system-ui, sans-serif;
      color: #ECEAF5; -webkit-font-smoothing: antialiased; }
    .chip { position: absolute; top: 18px; display: flex; align-items: center; gap: 10px;
      background: rgba(7, 6, 11, 0.85); border: 1px solid #332C4D; border-radius: 999px;
      padding: 8px 16px 8px 8px; font-size: 17px; font-weight: 500; letter-spacing: .01em;
      box-shadow: 0 6px 24px rgba(0,0,0,.45); transition: opacity 200ms ease; }
    .where { left: 18px; }
    .where .n { background: #7C3AED; color: #fff; border-radius: 999px; padding: 3px 11px;
      font-weight: 700; font-size: 15px; }
    .where .path { color: #22D3EE; font-family: var(--font-jetbrains-mono, "JetBrains Mono"), Consolas, monospace; font-size: 15px; }
    .mode { right: 18px; padding: 8px 16px; font-size: 15px; }
    .mode .dot { width: 10px; height: 10px; border-radius: 50%; background: #FBBF24;
      box-shadow: 0 0 10px #FBBF24; }
    .mode.live .dot { background: #34D399; box-shadow: 0 0 10px #34D399; }
    .what { position: absolute; left: 50%; bottom: 34px; transform: translateX(-50%);
      max-width: 1240px; width: max-content; background: rgba(7, 6, 11, 0.85);
      border: 1px solid #332C4D; border-left: 5px solid #7C3AED; border-radius: 14px;
      padding: 14px 24px; font-size: 26px; line-height: 1.35; font-weight: 500; text-align: center;
      display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
      box-shadow: 0 10px 34px rgba(0,0,0,.5); transition: opacity 220ms ease, top 250ms ease, bottom 250ms ease; }
    .what.top { bottom: auto; top: 78px; }
    .what.hidden, .chip.hidden { opacity: 0; }
    .hl { position: absolute; border: 3px solid #22D3EE; border-radius: 14px; opacity: 0;
      transform: scale(1.04); transition: opacity 300ms ease, transform 300ms ease;
      box-shadow: 0 0 0 5px rgba(34, 211, 238, 0.22), 0 0 34px rgba(34, 211, 238, 0.65),
        inset 0 0 18px rgba(34, 211, 238, 0.18); }
    .hl.on { opacity: 1; transform: scale(1); }
    .hl .lab { position: absolute; left: -3px; top: -38px; background: #22D3EE; color: #07060B;
      font-weight: 700; font-size: 16px; padding: 5px 12px; border-radius: 9px 9px 9px 2px;
      white-space: nowrap; }
    .hl.below .lab { top: auto; bottom: -38px; border-radius: 2px 9px 9px 9px; }
    .cursor { position: absolute; width: 22px; height: 22px; margin: -11px 0 0 -11px; border-radius: 50%;
      background: rgba(236, 234, 245, 0.95); border: 3px solid #22D3EE;
      box-shadow: 0 0 14px rgba(34, 211, 238, .8); transition: transform 120ms ease; left: -50px; top: -50px; }
    .cursor.down { transform: scale(0.7); }
    .ripple { position: absolute; width: 16px; height: 16px; margin: -8px 0 0 -8px; border-radius: 50%;
      border: 3px solid #22D3EE; animation: rip 500ms ease-out forwards; }
    @keyframes rip { to { transform: scale(4); opacity: 0; } }
    .curtain { position: absolute; inset: 0; background: #07060B; display: flex; flex-direction: column;
      align-items: center; justify-content: center; gap: 22px; opacity: 0; transition: opacity 250ms ease; }
    .curtain.on { opacity: 1; }
    .curtain .t { font-size: 40px; font-weight: 600; }
    .curtain .bar { width: 260px; height: 4px; border-radius: 4px;
      background: linear-gradient(90deg, #7C3AED, #22D3EE); }
    @media (prefers-reduced-motion: reduce) { .hl, .what, .curtain, .chip { transition: none; } .ripple { animation: none; } }
  `;

  let root, whereEl, whatEl, modeEl, hlEl, hlLab, cursorEl, curtainEl;
  function build() {
    if (root || !document.documentElement) return;
    const host = document.createElement("cgx-overlay");
    document.documentElement.appendChild(host);
    const shadow = host.attachShadow({ mode: "open" });
    shadow.innerHTML = `<style>${CSS}</style><div class="root">
      <div class="hl"><span class="lab"></span></div>
      <div class="chip where hidden"><span class="n"></span><span class="name"></span><span class="path"></span></div>
      <div class="chip mode hidden"><span class="dot"></span><span class="txt"></span></div>
      <div class="what hidden"></div>
      <div class="curtain"><div class="t"></div><div class="bar"></div></div>
      <div class="cursor"></div></div>`;
    root = shadow.querySelector(".root");
    whereEl = shadow.querySelector(".where");
    whatEl = shadow.querySelector(".what");
    modeEl = shadow.querySelector(".mode");
    hlEl = shadow.querySelector(".hl");
    hlLab = shadow.querySelector(".lab");
    cursorEl = shadow.querySelector(".cursor");
    curtainEl = shadow.querySelector(".curtain");
    const style = document.createElement("style");
    style.textContent =
      "nextjs-portal{display:none!important}.cgx-blur{filter:blur(7px)!important}" +
      "html{scroll-behavior:auto!important}";
    (document.head || document.documentElement).appendChild(style);
    render();
    requestAnimationFrame(track);
  }

  function render() {
    if (!root) return;
    const m = /^Step (\d+) · (.*) · (\S+)$/.exec(state.where || "");
    whereEl.classList.toggle("hidden", !m);
    if (m) {
      whereEl.querySelector(".n").textContent = `Step ${m[1]}`;
      whereEl.querySelector(".name").textContent = m[2];
      whereEl.querySelector(".path").textContent = m[3];
    }
    modeEl.classList.toggle("hidden", !state.mode);
    modeEl.classList.toggle("live", state.mode.startsWith("Live AI"));
    modeEl.querySelector(".txt").textContent = state.mode;
    if (whatEl.textContent !== state.what) {
      whatEl.classList.add("hidden");
      setTimeout(() => {
        whatEl.textContent = state.what;
        whatEl.classList.toggle("hidden", !state.what);
      }, state.what && whatEl.textContent ? 180 : 0);
    }
    hlLab.textContent = state.label || "";
    curtainEl.querySelector(".t").textContent = state.curtain || "";
    curtainEl.classList.toggle("on", !!state.curtain);
  }

  const overlaps = (a, b) => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
  function track() {
    const el = document.querySelector("[data-cgx-target]");
    if (el && state.label !== null && hlEl) {
      const r = el.getBoundingClientRect();
      const pad = 8;
      const box = { left: r.left - pad, top: r.top - pad, right: r.right + pad, bottom: r.bottom + pad };
      box.left = Math.max(4, box.left);
      box.top = Math.max(4, box.top);
      box.right = Math.min(innerWidth - 4, box.right);
      box.bottom = Math.min(innerHeight - 4, box.bottom);
      Object.assign(hlEl.style, {
        left: `${box.left}px`, top: `${box.top}px`,
        width: `${Math.max(0, box.right - box.left)}px`, height: `${Math.max(0, box.bottom - box.top)}px`,
      });
      hlEl.classList.toggle("below", box.top < 120);
      hlEl.classList.add("on");
      // keep the caption off the highlighted element
      const bottomZone = { left: innerWidth / 2 - 640, right: innerWidth / 2 + 640, top: innerHeight - 160, bottom: innerHeight };
      const topZone = { left: innerWidth / 2 - 640, right: innerWidth / 2 + 640, top: 70, bottom: 190 };
      if (overlaps(box, bottomZone) && !overlaps(box, topZone)) whatEl.classList.add("top");
      else whatEl.classList.remove("top");
      const chipZone = whereEl.getBoundingClientRect();
      whereEl.style.opacity = overlaps(box, chipZone) ? "0.25" : "";
    } else if (hlEl) {
      hlEl.classList.remove("on");
      whatEl.classList.remove("top");
      whereEl.style.opacity = "";
    }
    requestAnimationFrame(track);
  }

  addEventListener("mousemove", (e) => {
    if (!cursorEl) return;
    cursorEl.style.left = `${e.clientX}px`;
    cursorEl.style.top = `${e.clientY}px`;
  }, true);
  addEventListener("mousedown", (e) => {
    if (!root) return;
    cursorEl.classList.add("down");
    const r = document.createElement("div");
    r.className = "ripple";
    r.style.left = `${e.clientX}px`;
    r.style.top = `${e.clientY}px`;
    root.appendChild(r);
    setTimeout(() => r.remove(), 600);
  }, true);
  addEventListener("mouseup", () => cursorEl && cursorEl.classList.remove("down"), true);

  window.__cgx = {
    where(v) { state.where = v || ""; save(); render(); },
    what(v) { state.what = v || ""; save(); render(); },
    mode(v) { state.mode = v || ""; save(); render(); },
    curtain(v) { state.curtain = v || ""; save(); render(); },
    highlight(label) {
      state.label = label || "";
      if (!label) document.querySelectorAll("[data-cgx-target]").forEach((e) => e.removeAttribute("data-cgx-target"));
      if (hlEl && label) {
        hlEl.classList.remove("on");
        void hlEl.offsetWidth; // restart the 300 ms entrance animation
      }
      save(); render();
    },
    reset() { state.where = ""; state.what = ""; state.label = ""; save(); render(); },
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", build);
  else build();
})();
