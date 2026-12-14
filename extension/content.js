/* Lisanly extension: underlines Lisan al-Dawat mistakes in text boxes on any page.
   Works in <textarea> and in rich editors (contenteditable: Gmail, WhatsApp Web...).
   Text is checked only when it contains Arabic-script letters, and only in the box you are typing in. */
(function () {
  "use strict";
  if (window.__lisanly) return;
  window.__lisanly = true;
  var B = typeof browser !== "undefined" ? browser : chrome;
  var AR = /[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]/;
  var HAR = /[ً-ٰٟـۖ-ۭ]/g;
  var LISAN_FONT = '"Lisanly Kanz al Lulu","Kanz al Lulu","Noto Naskh Arabic",serif';
  var MAX = 20000;
  // the space is included so the two-word title بهن صاحبة can join into its Kanz shape
  var AR_RANGE = "U+0020, U+00A0, U+0600-06FF, U+0750-077F, U+FB50-FDFF, U+FE70-FEFF";

  /* Show Lisan letters in Kanz al-Lulu inside the box being typed in (on this screen only;
     the font is not added to the message, so other people see their own font) */
  var fontStyle = null;
  function setBoxFont(el) {
    if (!el) return;
    if (!useFont || !on) {
      if (el.hasAttribute("data-lisanly-font")) { el.removeAttribute("data-lisanly-font"); el.style.removeProperty("--lisanly-ff"); }
      return;
    }
    if (!fontStyle || !fontStyle.isConnected) {
      fontStyle = document.createElement("style");
      fontStyle.textContent = "[data-lisanly-font],[data-lisanly-font] *{font-family:var(--lisanly-ff)!important}";
      (document.head || document.documentElement).appendChild(fontStyle);
    }
    if (el.getAttribute("data-lisanly-font") === "1" && el.style.getPropertyValue("--lisanly-ff")) return;
    var orig = getComputedStyle(el).fontFamily || "sans-serif";
    el.style.setProperty("--lisanly-ff", '"Lisanly Kanz Text",' + orig);
    el.setAttribute("data-lisanly-font", "1");
  }

  /* Kanz keyboard: old Kanz fonts drew special letters from doubled keys (ثث = پ).
     Lisanly turns those key codes into the real letters as you type, so the text is correct everywhere. */
  var PAIR = { "ث": "پ", "ح": "چ", "ك": "گ", "ض": "ٹ", "ظ": "ه", "س": "ے", "ط": "ں" };
  var FINAL_ONLY = "سط"; // ے and ں only end a word, so سس inside a word (سستي) is left alone
  var MARK = { "د\u064C": "ڈ", "ر\u064C": "ڑ", "ى\u0652": "ى" };
  var LETTER = /[\u0621-\u064A\u066E-\u06D3\u06D5\u06EE-\u06FF\u0750-\u077F]/;
  function runFix(L, n, wordEnd) {
    var sp = PAIR[L];
    if (FINAL_ONLY.indexOf(L) >= 0) return wordEnd ? new Array(n - 1).join(L) + sp : null; // سسس = سے
    return (n % 2 ? L : "") + new Array(Math.floor(n / 2) + 1).join(sp);
  }
  var SHORT = { "\u061B": "چهے" }; // Kanz shortcut keys: ؛ (Shift+P on the Kanz/Arabic layout) is drawn as چهے
  /* { and } draw a small noon (nasal sound) and a small jeem (emphasis) over a joining letter:
     the Unicode small high noon and small high jeem, right after an Arabic letter. */
  var SMALL = { "{": "\u06E8", "}": "\u06DA" };
  function keyText(t) {
    t = t.replace(/[{}]/g, function (c, at, all) { return at > 0 && LETTER.test(all.charAt(at - 1)) ? SMALL[c] : c; });
    return t;
  }
  /* Kanz honorifics: typed as spaced letters after a name (محمد ص ع). Turned into the standard Unicode
     honorific signs, so they show in any font: ﷺ, ؑ (alayhis salaam), ؓ (radiyallahu anhu). */
  var HON = { "ص ع": " \uFDFA", "صلع": " \uFDFA", "ع م": "\u0611", "رض": "\u0613",
    // no Unicode sign exists for these three: written in brackets so every font shows them as an honorific
    "ط ع": " (ط ع)", "قس": " (قس)", "د م": " (د م)" };
  var HON_RE = /(\s)(ص ع|صلع|ع م|رض|ط ع|قس|د م)(?=\s|$)/g;
  function honText(t) {
    return t.replace(HON_RE, function (m, sp, k, at, all) { return at > 0 && LETTER.test(all.charAt(at - 1)) ? HON[k] : m; });
  }
  function kanzText(t) {
    t = honText(t);
    t = t.replace(/[\u061B]/g, function (c) { return SHORT[c]; });
    t = keyText(t);
    t = t.replace(/([درى])([\u064C\u0652])/g, function (m) { return MARK[m] || m; });
    return t.replace(/([ثحكضظسط])\1+/g, function (m, L, at, all) {
      var r = runFix(L, m.length, !LETTER.test(all.charAt(at + m.length)));
      return r == null ? m : r;
    });
  }
  function hasKanz(t) { return kanzText(t) !== t; }
  function bare(w) { return w.replace(HAR, ""); }
  function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }

  /* settings */
  var on = true, ignored = new Set(), useFont = true, useKanz = true, usePanel = true;
  function readSettings() {
    B.storage.sync.get(["enabled", "offSites", "font", "kanz", "panel"]).then(function (s) {
      var off = (s.offSites || []).indexOf(location.hostname) >= 0;
      var was = on;
      useFont = s.font !== false;
      useKanz = s.kanz !== false;
      usePanel = s.panel !== false;
      if (cur) draw();
      if (cur) setBoxFont(cur.el);
      on = s.enabled !== false && !off;
      if (!on) detach(); else if (!was && document.activeElement) attach(deepActive());
    }, function () {});
  }
  readSettings();
  B.storage.onChanged.addListener(function (ch) {
    if (ch.enabled || ch.offSites || ch.font || ch.kanz || ch.panel) readSettings();
    if (ch.known && cur) schedule(0);
  });

  /* font: sent by the extension itself, so page security rules cannot block it */
  var fontReady = false;
  function loadFont() {
    if (fontReady) return;
    fontReady = true;
    // way 1: a font file link (works on most sites)
    try {
      var url = B.runtime.getURL("fonts/kanz-al-lulu.woff2"), st = document.createElement("style");
      st.textContent = '@font-face{font-family:"Lisanly Kanz al Lulu";src:url("' + url + '") format("woff2")}' +
        '@font-face{font-family:"Lisanly Kanz Text";src:url("' + url + '") format("woff2");unicode-range:' + AR_RANGE + ";size-adjust:120%}";
      (document.head || document.documentElement).appendChild(st);
    } catch (x) {}
    // way 2: the font's bytes, handed over by the extension (works where a site blocks font links)
    B.runtime.sendMessage({ type: "font" }).then(function (r) {
      if (!r || !r.font) { console.warn("Lisanly: font not received", r && r.error); return; }
      var bin = atob(r.font), buf = new Uint8Array(bin.length);
      for (var i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
      // one face for our cards, one for text boxes: Lisan letters only, a little larger so small email text stays readable
      var f = new FontFace("Lisanly Kanz al Lulu", buf.buffer);
      var t = new FontFace("Lisanly Kanz Text", buf.buffer, { unicodeRange: AR_RANGE, sizeAdjust: "120%" });
      f.load().then(function () { document.fonts.add(f); }, function (e) { console.warn("Lisanly: font failed", e); });
      t.load().then(function () { document.fonts.add(t); }, function (e) { console.warn("Lisanly: font failed", e); });
    }, function () { fontReady = false; });
  }

  /* overlay: one shadow root holds underlines, the badge and the card */
  var host, root, layer, badge, card, mirror;
  function ui() {
    if (host && host.isConnected) return;
    host = document.createElement("lisanly-overlay");
    host.style.cssText = "all:initial;position:absolute;top:0;left:0;width:0;height:0;z-index:2147483647";
    root = host.attachShadow({ mode: "closed" });
    root.innerHTML = "<style>" + CSS + "</style><div class=layer></div><button class=badge type=button aria-label=\"Lisanly\"></button><div class=panel hidden><div class=ph><span class=pt>Lisanly preview</span><button type=button data-p=min aria-label=\"Shrink\">\u2013</button><button type=button data-p=close aria-label=\"Hide\">\u00d7</button></div><div class=pb dir=rtl></div></div><div class=card role=dialog hidden></div><div class=mirror aria-hidden=true></div>";
    layer = root.querySelector(".layer");
    badge = root.querySelector(".badge");
    card = root.querySelector(".card");
    mirror = root.querySelector(".mirror");
    (document.body || document.documentElement).appendChild(host);
    badge.addEventListener("mousedown", function (e) { e.preventDefault(); });
    badge.addEventListener("click", function () {
      if (!cur) return;
      if (cur.error) { showMsg(cur.error); return; }
      if (cur.issues.length) openCard(0); else showMsg(cur.text && AR.test(cur.text) ? "All clear. Every word matches the dictionary." : "Type in Lisan al-Dawat and Lisanly will check it.");
    });
    card.addEventListener("mousedown", function (e) { e.preventDefault(); }); // keep the cursor in the text box
    card.addEventListener("click", onCard);
    panel = root.querySelector(".panel"); pbody = root.querySelector(".pb");
    panel.addEventListener("mousedown", function (e) { e.preventDefault(); }); // keep the cursor in the text box
    panel.addEventListener("click", function (e) {
      var b = e.target.closest("[data-p]"), m = e.target.closest("mark[data-i]");
      if (b && b.dataset.p === "min") { panelMin = !panelMin; B.storage.local.set({ panelMin: panelMin }); draw(); }
      else if (b && b.dataset.p === "close") { panelHidden = cur && cur.el; draw(); }
      else if (m) openCard(+m.dataset.i);
    });
    panel.querySelector(".ph").addEventListener("pointerdown", function (e) {
      if (e.target.closest("button")) return;
      var r = panel.getBoundingClientRect(), ox = e.clientX - r.left, oy = e.clientY - r.top;
      function mv(ev) { panelPos = { x: Math.max(0, Math.min(ev.clientX - ox, innerWidth - 60)), y: Math.max(0, Math.min(ev.clientY - oy, innerHeight - 30)) }; placePanel(); }
      function up() { removeEventListener("pointermove", mv, true); removeEventListener("pointerup", up, true); if (panelPos) B.storage.local.set({ panelPos: panelPos }); }
      addEventListener("pointermove", mv, true); addEventListener("pointerup", up, true);
      e.preventDefault();
    });
  }

  /* floating preview panel: shows what you type, live, in Kanz al-Lulu */
  var panel, pbody, panelMin = false, panelPos = null, panelHidden = null;
  B.storage.local.get(["panelMin", "panelPos"]).then(function (s) { panelMin = !!s.panelMin; panelPos = s.panelPos || null; }, function () {});
  function liveText(f) { return f.rich ? readRich(f.el).text : f.el.value; }
  function renderPanel(f, box) {
    if (!panel) return;
    var t = f && usePanel && panelHidden !== f.el ? liveText(f) : "";
    if (!t || !AR.test(t)) { panel.hidden = true; return; }
    panel.hidden = false;
    panel.classList.toggle("min", panelMin);
    panel.querySelector("[data-p=min]").textContent = panelMin ? "+" : "\u2013";
    panel.querySelector("[data-p=min]").setAttribute("aria-label", panelMin ? "Open" : "Shrink");
    var n = f.issues.length && t === f.text ? f.issues.length : 0;
    panel.querySelector(".pt").textContent = "Lisanly preview" + (n ? " \u00b7 " + n + " to review" : "");
    if (!panelMin) {
      var h = "", p = 0, atEnd = pbody.scrollTop + pbody.clientHeight >= pbody.scrollHeight - 4;
      if (n) f.issues.forEach(function (x, i) { h += esc(t.slice(p, x.start)) + '<mark data-i="' + i + '" class="' + (x.type !== "spelling" ? "v" : "") + '">' + esc(t.slice(x.start, x.end)) + "</mark>"; p = x.end; });
      h += esc(t.slice(p));
      if (pbody.innerHTML !== h) { pbody.innerHTML = h; if (atEnd) pbody.scrollTop = pbody.scrollHeight; }
    }
    placePanel(box);
  }
  function placePanel(box) {
    if (!panel || panel.hidden) return;
    var w = panel.offsetWidth, h = panel.offsetHeight, x, y;
    if (panelPos) { x = panelPos.x; y = panelPos.y; }
    else if (box) { // beside the box (left, then right), else above, else below
      y = Math.min(box.top, innerHeight - h - 8);
      if (box.left - w - 12 >= 8) x = box.left - w - 12;
      else if (box.right + w + 12 <= innerWidth - 8) x = box.right + 12;
      else {
        x = box.right - w;
        y = box.top - h - 10;
        if (y < 8) y = box.bottom + 10;
        if (y + h > innerHeight - 8) y = Math.max(8, innerHeight - h - 8);
      }
    } else return;
    panel.style.left = Math.max(8, Math.min(x, innerWidth - w - 8)) + "px";
    panel.style.top = Math.max(8, Math.min(y, innerHeight - h - 8)) + "px";
  }

  var CSS = [
    ":host{all:initial}",
    ".layer{position:fixed;inset:0;pointer-events:none;overflow:hidden}",
    ".u{position:fixed;height:3px;border-radius:2px;pointer-events:none;background:#c8372d;opacity:.85}",
    ".u.v{background:#0d7a73}",
    ".u.on{height:4px;opacity:1}",
    ".badge{position:fixed;display:none;align-items:center;justify-content:center;min-width:26px;height:26px;padding:0 7px;border-radius:13px;border:2px solid #fff;",
    "  background:#1d3f8f;color:#fff;font:700 13px/1 system-ui,sans-serif;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.25);pointer-events:auto}",
    ".badge.err{background:#c8372d}.badge.ok{background:#0d7a73}.badge.busy{opacity:.7}.badge.off{background:#8a91a3}",
    ".card{position:fixed;box-sizing:border-box;width:300px;max-width:calc(100vw - 16px);background:#fff;color:#141a2b;border:1px solid #dfe3ec;border-radius:12px;",
    "  box-shadow:0 10px 30px rgba(20,26,43,.22);padding:14px 16px;font:14px/1.45 system-ui,-apple-system,'Segoe UI',sans-serif;pointer-events:auto;text-align:left;direction:ltr}",
    ".card[hidden]{display:none}",
    ".kind{font-size:12px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:#c8372d}",
    ".card.v .kind{color:#0d7a73}",
    ".word{font:26px/1.6 " + LISAN_FONT + ";direction:rtl;text-align:right;margin:2px 0}",
    ".word s{text-decoration-color:#c8372d;text-decoration-thickness:2px}",
    ".word.lat{font:600 18px/1.6 system-ui,sans-serif;direction:ltr;text-align:left}",
    ".why{margin:0 0 10px;color:#5b6378}",
    ".ar{font-family:" + LISAN_FONT + ";font-size:1.25em;direction:rtl;unicode-bidi:isolate}",
    ".sug{display:flex;flex-wrap:wrap;gap:8px;direction:rtl;margin-bottom:10px}",
    ".sug button{font:24px/1.3 " + LISAN_FONT + ";min-height:44px;padding:2px 14px;border-radius:8px;border:1px solid #1d3f8f;background:#1d3f8f;color:#fff;cursor:pointer}",
    ".sug button:hover,.sug button:focus-visible{background:#16316f}",
    ".acts{display:flex;gap:8px;flex-wrap:wrap}",
    ".acts button{font:600 13px/1 system-ui,sans-serif;min-height:36px;padding:0 12px;border-radius:8px;border:1px solid #dfe3ec;background:#f5f7fb;color:#141a2b;cursor:pointer}",
    ".acts button:hover{background:#e9edf6}",
    ".foot{display:flex;justify-content:space-between;align-items:center;margin-top:10px;font-size:12px;color:#8a91a3}",
    ".nav button{font:600 13px/1 system-ui,sans-serif;border:0;background:none;color:#1d3f8f;cursor:pointer;padding:4px 6px}",
    ".x{position:absolute;top:6px;right:8px;border:0;background:none;font:20px/1 system-ui;color:#8a91a3;cursor:pointer;padding:4px}",
    ".mirror{position:absolute;visibility:hidden;top:0;left:-9999px;overflow:hidden;white-space:pre-wrap;overflow-wrap:break-word}",
    ".panel{position:fixed;box-sizing:border-box;width:420px;max-width:calc(100vw - 16px);background:#fff;border:1px solid #c9d2e8;border-radius:12px;box-shadow:0 10px 30px rgba(20,26,43,.22);pointer-events:auto;overflow:hidden;font:13px/1.4 system-ui,-apple-system,'Segoe UI',sans-serif}",
    ".panel[hidden]{display:none}",
    ".ph{display:flex;align-items:center;gap:4px;background:#1d3f8f;color:#fff;padding:0 4px 0 12px;height:34px;cursor:move;user-select:none;touch-action:none}",
    ".pt{flex:1;font-weight:600}",
    ".ph button{border:0;background:none;color:#fff;font:600 18px/1 system-ui;cursor:pointer;width:30px;height:30px;border-radius:6px}",
    ".ph button:hover{background:rgba(255,255,255,.15)}",
    ".pb{max-height:220px;overflow:auto;padding:10px 16px;font:28px/1.9 " + LISAN_FONT + ";color:#141a2b;white-space:pre-wrap;overflow-wrap:break-word;text-align:right}",
    ".panel.min{width:220px}.panel.min .pb{display:none}",
    ".pb mark{background:none;color:inherit;text-decoration:underline 3px #c8372d;text-underline-offset:8px;cursor:pointer}",
    ".pb mark.v{text-decoration-color:#0d7a73}",
    "@media (prefers-color-scheme:dark){.panel{background:#151d31;border-color:#273049}.pb{color:#e6eaf4}}",
    "@media (prefers-color-scheme:dark){.card{background:#151d31;color:#e6eaf4;border-color:#273049}.why{color:#9aa3ba}.acts button{background:#0d1322;color:#e6eaf4;border-color:#273049}.nav button{color:#8fb0ff}}"
  ].join("\n");

  /* which element is being typed in */
  function deepActive() {
    var a = document.activeElement;
    while (a && a.shadowRoot && a.shadowRoot.activeElement) a = a.shadowRoot.activeElement;
    return a;
  }
  function editableOf(el) {
    if (!el || el.nodeType !== 1) return null;
    if (el.tagName === "TEXTAREA") return el.readOnly || el.disabled ? null : el;
    if (el.tagName === "INPUT") // one-line boxes such as an email subject
      return /^(text|search)$/.test((el.getAttribute("type") || "text").toLowerCase()) && !el.readOnly && !el.disabled ? el : null;
    if (!el.isContentEditable) return null;
    var top = el;
    while (top.parentElement && top.parentElement.isContentEditable) top = top.parentElement;
    return top;
  }

  /* text of the box, and a map from text positions back to the page (rich editors) */
  var BLOCK = /^(ADDRESS|ARTICLE|ASIDE|BLOCKQUOTE|DD|DIV|DL|DT|FIELDSET|FIGCAPTION|FIGURE|FOOTER|FORM|H[1-6]|HEADER|HR|LI|MAIN|NAV|OL|P|PRE|SECTION|TABLE|TR|TD|TH|UL)$/;
  function readRich(el) {
    var text = "", segs = [];
    function nl() { if (text && text[text.length - 1] !== "\n") text += "\n"; }
    (function walk(n) {
      for (var c = n.firstChild; c; c = c.nextSibling) {
        if (c.nodeType === 3) { segs.push({ n: c, s: text.length, e: text.length + c.data.length }); text += c.data; }
        else if (c.nodeType === 1) {
          if (c.tagName === "BR") { text += "\n"; continue; }
          if (/^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE)$/.test(c.tagName) || c.getAttribute("contenteditable") === "false") continue;
          var blk = BLOCK.test(c.tagName);
          if (blk) nl();
          walk(c);
          if (blk) nl();
        }
      }
    })(el);
    return { text: text, segs: segs };
  }
  function point(segs, i, end) {
    for (var k = 0; k < segs.length; k++) {
      var g = segs[k];
      if (i >= g.s && (i < g.e || (end && i === g.e))) return { n: g.n, o: i - g.s };
    }
    return null;
  }
  function domRange(segs, s, e) {
    var a = point(segs, s, false), b = point(segs, e, true);
    if (!a || !b) return null;
    var r = document.createRange();
    try { r.setStart(a.n, a.o); r.setEnd(b.n, b.o); } catch (x) { return null; }
    return r;
  }

  /* state of the box being checked */
  var cur = null; // {el, rich, text, segs, issues, active, error, seq, busy}
  var timer = 0, seq = 0;

  function readField(f) {
    if (f.rich) { var r = readRich(f.el); f.text = r.text; f.segs = r.segs; }
    else f.text = f.el.value;
  }

  function attach(el) {
    var ed = editableOf(el);
    if (!ed || !on) { if (cur && (!ed || ed !== cur.el)) detach(); return; }
    if (cur && cur.el === ed) return;
    detach();
    panelHidden = null;
    cur = { el: ed, rich: ed.tagName !== "TEXTAREA" && ed.tagName !== "INPUT", line: ed.tagName === "INPUT", text: "", segs: [], issues: [], active: -1, error: null, busy: false };
    ui(); loadFont(); setBoxFont(ed);
    if (window.ResizeObserver) { ro = new ResizeObserver(draw); ro.observe(ed); }
    schedule(0);
  }
  var ro = null;
  function detach() {
    clearTimeout(timer);
    if (ro) { ro.disconnect(); ro = null; }
    cur = null;
    if (layer) { layer.innerHTML = ""; badge.style.display = "none"; closeCard(); panel.hidden = true; }
  }

  function schedule(ms) { clearTimeout(timer); timer = setTimeout(run, ms); }
  function run() {
    var f = cur;
    if (!f || !on) return;
    readField(f);
    var text = f.text.slice(0, MAX), my = ++seq;
    if (!AR.test(text)) { f.issues = []; f.error = null; f.busy = false; closeCard(); draw(); return; }
    f.busy = true; draw();
    B.runtime.sendMessage({ type: "check", text: text, ignored: Array.from(ignored) }).then(function (res) {
      if (my !== seq || cur !== f) return;
      f.busy = false;
      readField(f);
      if (f.text.slice(0, MAX) !== text) { schedule(300); return; } // they kept typing
      if (!res || res.error) { f.error = (res && res.error) || "Lisanly is not responding"; f.issues = []; }
      else { f.error = null; f.issues = res.issues || []; }
      if (f.active >= f.issues.length) closeCard();
      draw();
      if (!card.hidden && f.active >= 0) openCard(f.active);
    }, function () { if (cur === f) { f.busy = false; f.error = "Lisanly was updated. Reload this page."; draw(); } });
  }

  /* where each mistake is on screen */
  var MIRROR_PROPS = ["boxSizing", "width", "paddingTop", "paddingRight", "paddingBottom", "paddingLeft", "borderTopWidth", "borderRightWidth", "borderBottomWidth", "borderLeftWidth",
    "borderTopStyle", "borderRightStyle", "borderBottomStyle", "borderLeftStyle", "fontFamily", "fontSize", "fontWeight", "fontStyle", "fontStretch", "fontVariant", "fontFeatureSettings",
    "lineHeight", "letterSpacing", "wordSpacing", "textIndent", "textTransform", "textAlign", "direction", "tabSize", "whiteSpace", "wordBreak", "overflowWrap", "unicodeBidi"];
  function rectsFor(f) {
    var out = f.issues.map(function () { return []; });
    if (!f.issues.length) return out;
    if (f.rich) {
      f.issues.forEach(function (x, i) {
        var r = domRange(f.segs, x.start, x.end);
        if (r) out[i] = Array.from(r.getClientRects()).filter(function (q) { return q.width > 0; });
      });
      return out;
    }
    var ta = f.el, cs = getComputedStyle(ta), st = mirror.style, box = ta.getBoundingClientRect();
    MIRROR_PROPS.forEach(function (p) { st[p] = cs[p]; });
    st.width = box.width + "px";
    st.height = "auto";
    st.whiteSpace = f.line || cs.whiteSpace === "nowrap" ? "pre" : "pre-wrap";
    if (f.line) { // a one-line box centres its text: match that with the line height
      var inner = box.height - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom) - parseFloat(cs.borderTopWidth) - parseFloat(cs.borderBottomWidth);
      st.lineHeight = Math.max(inner, 1) + "px"; st.height = box.height + "px";
    }
    st.left = "0px"; st.top = "0px";
    var t = f.text, h = "", p = 0;
    f.issues.forEach(function (x, i) { h += esc(t.slice(p, x.start)) + '<span data-i="' + i + '">' + esc(t.slice(x.start, x.end)) + "</span>"; p = x.end; });
    mirror.innerHTML = h + esc(t.slice(p)) + "​";
    // scrollbars make the text area narrower than its box
    var sb = ta.offsetWidth - ta.clientWidth - parseFloat(cs.borderLeftWidth) - parseFloat(cs.borderRightWidth);
    if (sb > 0) st.width = (box.width - sb) + "px";
    var m = mirror.getBoundingClientRect(), dx = box.left - m.left - ta.scrollLeft, dy = box.top - m.top - ta.scrollTop;
    if (sb > 0 && cs.direction === "rtl") dx += sb;
    mirror.querySelectorAll("span[data-i]").forEach(function (s) {
      out[+s.dataset.i] = Array.from(s.getClientRects()).filter(function (q) { return q.width > 0; }).map(function (q) {
        return { left: q.left + dx, right: q.right + dx, top: q.top + dy, bottom: q.bottom + dy, width: q.width, height: q.height };
      });
    });
    mirror.innerHTML = "";
    return out;
  }

  var rects = [], raf = 0;
  function draw() { if (!raf) raf = requestAnimationFrame(function () { raf = 0; paint(); }); }
  function paint() {
    if (!layer) return;
    var f = cur;
    if (!f || !f.el.isConnected) { if (f) detach(); return; }
    var box = f.el.getBoundingClientRect();
    rects = rectsFor(f);
    var clip = visibleBox(f.el, box), h = "";
    rects.forEach(function (list, i) {
      var x = f.issues[i], cls = "u" + (x.type !== "spelling" ? " v" : "") + (i === f.active && !card.hidden ? " on" : "");
      list.forEach(function (q) {
        var y = q.bottom - 2;
        if (y < clip.top || y > clip.bottom) return;
        var l = Math.max(q.left, clip.left), r = Math.min(q.right, clip.right);
        if (r - l < 2) return;
        h += '<div class="' + cls + '" style="left:' + l + "px;top:" + y + "px;width:" + (r - l) + 'px"></div>';
      });
    });
    layer.innerHTML = h;
    renderPanel(f, box);
    // badge in the corner where the text ends (bottom-left for right-to-left text)
    var hasAr = AR.test(f.text);
    if (!hasAr && !f.error) { badge.style.display = "none"; return; }
    var ecs = getComputedStyle(f.el);
    // one-line boxes keep the site's text direction, so put the badge at the empty end
    var rtl = f.line ? (ecs.direction === "rtl" || ecs.textAlign === "right") : ecs.direction === "rtl" || hasAr;
    var bx = rtl ? Math.max(clip.left, box.left) + 6 : Math.min(clip.right, box.right) - 32;
    var by = f.line ? box.top + (box.height - 26) / 2 : Math.min(clip.bottom, box.bottom) - 32;
    if (by < 0 || by > innerHeight || bx < 0 || bx > innerWidth) { badge.style.display = "none"; return; }
    badge.style.display = "flex";
    badge.style.left = bx + "px"; badge.style.top = by + "px";
    badge.className = "badge" + (f.error ? " off" : f.issues.length ? " err" : " ok") + (f.busy ? " busy" : "");
    badge.textContent = f.error ? "!" : f.issues.length ? String(f.issues.length) : "✓";
    badge.title = f.error ? "Lisanly: " + f.error : f.issues.length ? "Lisanly: " + f.issues.length + " to review" : "Lisanly: all clear";
  }
  function visibleBox(el, box) {
    var c = { left: box.left, right: box.right, top: box.top, bottom: box.bottom };
    for (var p = el.parentElement; p && p !== document.documentElement; p = p.parentElement) {
      var o = getComputedStyle(p);
      if (/(auto|scroll|hidden|clip)/.test(o.overflow + o.overflowX + o.overflowY)) {
        var r = p.getBoundingClientRect();
        c.left = Math.max(c.left, r.left); c.right = Math.min(c.right, r.right);
        c.top = Math.max(c.top, r.top); c.bottom = Math.min(c.bottom, r.bottom);
      }
    }
    c.left = Math.max(c.left, 0); c.top = Math.max(c.top, 0);
    c.right = Math.min(c.right, innerWidth); c.bottom = Math.min(c.bottom, innerHeight);
    return c;
  }

  /* suggestion card */
  function label(x) { return x.type === "english" ? "English word" : x.type === "hint" ? "Arabic word" : x.type === "style" ? "House style" : x.type === "form" ? "Letter form" : x.suggestions.length ? "Spelling" : "Unknown word"; }
  function reason(x) {
    var r = x.reason || {};
    if (x.type === "english") return "English word. Write it in Lisan al-Dawat letters:";
    if (x.type === "hint") return "This is an Arabic word. Did you mean the Lisan al-Dawat word?";
    if (x.type === "style") return 'The newest books write <span class="ar">' + esc(r.to) + "</span>.";
    if (x.type === "form") {
      if (r.kind === "letter") return 'Lisan al-Dawat writes <span class="ar">' + esc(r.to) + '</span> here, not <span class="ar">' + esc(r.from) + "</span>.";
      if (r.kind === "hamza") return "This word is written with a hamza.";
      return "Same word, written in a different letter form.";
    }
    return x.suggestions.length ? "Did you mean:" : "No close match. Is it a name or a new word?";
  }
  function openCard(i) {
    var f = cur;
    if (!f || !f.issues[i]) return;
    f.active = i;
    var x = f.issues[i], n = f.issues.length;
    card.className = "card" + (x.type !== "spelling" ? " v" : "");
    card.innerHTML = '<button class="x" data-a="close" aria-label="Close">×</button>' +
      '<div class="kind">' + label(x) + "</div>" +
      '<div class="word' + (x.type === "english" ? " lat" : "") + '"><s>' + esc(x.word) + "</s></div>" +
      '<p class="why">' + reason(x) + "</p>" +
      (x.suggestions.length ? '<div class="sug">' + x.suggestions.map(function (w, j) { return '<button data-s="' + j + '" aria-label="Replace with ' + esc(w) + '">' + esc(w) + "</button>"; }).join("") + "</div>" : "") +
      '<div class="acts"><button data-a="ignore">Ignore</button><button data-a="add">Add to my words</button></div>' +
      '<div class="foot"><span>Lisanly</span>' + (n > 1 ? '<span class="nav"><button data-a="prev" aria-label="Previous">‹</button>' + (i + 1) + " of " + n + '<button data-a="next" aria-label="Next">›</button></span>' : "") + "</div>";
    card.hidden = false;
    place(i);
    draw();
  }
  function showMsg(m) {
    if (!cur) return;
    cur.active = -1;
    card.className = "card";
    card.innerHTML = '<button class="x" data-a="close" aria-label="Close">×</button><div class="kind" style="color:#1d3f8f">Lisanly</div><p class="why" style="margin:6px 0 0">' + esc(m) + "</p>";
    card.hidden = false;
    var b = badge.getBoundingClientRect();
    card.style.left = Math.max(8, Math.min(b.left, innerWidth - card.offsetWidth - 8)) + "px";
    card.style.top = Math.max(8, b.top - card.offsetHeight - 8) + "px";
  }
  function place(i) {
    var q = (rects[i] && rects[i][0]) || badge.getBoundingClientRect();
    var w = card.offsetWidth, h = card.offsetHeight;
    var left = Math.max(8, Math.min(q.right - w, innerWidth - w - 8));
    var top = q.bottom + 8;
    if (top + h > innerHeight - 8) top = Math.max(8, q.top - h - 8);
    card.style.left = left + "px"; card.style.top = top + "px";
  }
  function closeCard() { if (card) { card.hidden = true; card.innerHTML = ""; } if (cur) cur.active = -1; }

  function onCard(e) {
    var b = e.target.closest("button");
    var f = cur;
    if (!b || !f) return;
    var x = f.issues[f.active];
    if (b.dataset.s != null && x) { replace(f, x, x.suggestions[+b.dataset.s]); return; }
    var a = b.dataset.a;
    if (a === "close") { closeCard(); draw(); return; }
    if (a === "next") { openCard((f.active + 1) % f.issues.length); return; }
    if (a === "prev") { openCard((f.active - 1 + f.issues.length) % f.issues.length); return; }
    if (!x) return;
    if (a === "ignore") { ignored.add(bare(x.word)); dropWord(f, x.word); return; }
    if (a === "add") {
      var w = bare(x.word);
      B.storage.sync.get("known").then(function (s) {
        var k = s.known || [];
        if (k.indexOf(w) < 0) k.push(w);
        return B.storage.sync.set({ known: k });
      });
      dropWord(f, x.word);
    }
  }
  function dropWord(f, word) {
    var w = bare(word), keep = f.issues.filter(function (y) { return bare(y.word) !== w; });
    f.issues = keep;
    if (keep.length) openCard(Math.min(f.active, keep.length - 1)); else closeCard();
    draw();
    schedule(50);
  }

  function replace(f, x, w) {
    readField(f);
    if (f.text.slice(x.start, x.end) !== x.word) { closeCard(); schedule(0); return; } // text moved on
    f.el.focus();
    var ok = false;
    if (!f.rich) {
      f.el.setSelectionRange(x.start, x.end);
      try { ok = document.execCommand("insertText", false, w); } catch (err) { ok = false; }
      if (!ok || f.el.value.slice(x.start, x.start + w.length) !== w) {
        f.el.setRangeText(w, x.start, x.end, "end");
        f.el.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertReplacementText", data: w }));
      }
    } else {
      var r = domRange(f.segs, x.start, x.end), sel = window.getSelection();
      if (!r) return;
      sel.removeAllRanges(); sel.addRange(r);
      try { ok = document.execCommand("insertText", false, w); } catch (err) { ok = false; }
      if (!ok) {
        r.deleteContents(); r.insertNode(document.createTextNode(w));
        f.el.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertReplacementText", data: w }));
      }
    }
    // show the change at once, then check again
    var d = w.length - (x.end - x.start), i = f.issues.indexOf(x);
    f.issues = f.issues.filter(function (y) { return y !== x; }).map(function (y) {
      return y.start > x.start ? Object.assign({}, y, { start: y.start + d, end: y.end + d }) : y;
    });
    readField(f);
    if (f.issues.length) openCard(Math.min(i, f.issues.length - 1)); else closeCard();
    draw();
    schedule(150);
  }

  /* Kanz keys while typing */
  var converting = false, kanzTimer = 0;
  function caretText() { // text before the cursor, and a way to replace the last n characters before it
    var f = cur;
    if (!f) return null;
    if (!f.rich) {
      var el = f.el, p = el.selectionStart;
      if (p !== el.selectionEnd) return null;
      return { before: el.value.slice(0, p), after: el.value.charAt(p), put: function (n, w) {
        el.setSelectionRange(p - n, p);
        var ok = false;
        try { ok = document.execCommand("insertText", false, w); } catch (x) {}
        if (!ok) { el.setRangeText(w, p - n, p, "end"); el.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText", data: w })); }
      } };
    }
    var sel = window.getSelection();
    if (!sel || !sel.isCollapsed || !sel.anchorNode || sel.anchorNode.nodeType !== 3) return null;
    var node = sel.anchorNode, o = sel.anchorOffset;
    return { before: node.data.slice(0, o), after: node.data.charAt(o), put: function (n, w) {
      var r = document.createRange();
      r.setStart(node, o - n); r.setEnd(node, o);
      sel.removeAllRanges(); sel.addRange(r);
      var ok = false;
      try { ok = document.execCommand("insertText", false, w); } catch (x) {}
      if (!ok) { r.deleteContents(); var tn = document.createTextNode(w); r.insertNode(tn); sel.collapse(tn, w.length); }
    } };
  }
  function liveKanz(data) {
    clearTimeout(kanzTimer);
    var c = caretText();
    if (!c) return;
    var b = c.before, fix = null, n = 0;
    var mk = MARK[b.slice(-2)];
    var hm = /\s$/.test(data) && b.match(/(\s)(ص ع|صلع|ع م|رض|ط ع|قس|د م)\s$/);
    if (hm && LETTER.test(b.charAt(hm.index - 1))) { fix = HON[hm[2]] + data; n = hm[0].length; }
    else if (SHORT[data]) { fix = SHORT[data]; n = data.length; }
    else if (SMALL[data] && LETTER.test(b.charAt(b.length - 2))) { fix = SMALL[data]; n = 1; }
    else if (mk) { fix = mk; n = 2; }
    else {
      var head = b.slice(0, b.length - data.length), L = head.charAt(head.length - 1);
      if (PAIR[L] && data.charAt(0) !== L) {
        var k = head.length - 1;
        while (k > 0 && head.charAt(k - 1) === L) k--;
        var run = head.length - k;
        if (run >= 2) {
          var r = runFix(L, run, !LETTER.test(data.charAt(0)));
          if (r != null) { fix = r + data; n = run + data.length; }
        }
      }
      if (fix == null && PAIR[b.charAt(b.length - 1)]) kanzTimer = setTimeout(kanzIdle, 1200); // a code at the end of a word: wait to see
    }
    if (fix == null) return;
    converting = true;
    try { c.put(n, fix); } finally { converting = false; }
  }
  function kanzIdle() { // they stopped typing right after a doubled key: finish the word
    var c = caretText();
    if (!c || LETTER.test(c.after)) return;
    var b = c.before, L = b.charAt(b.length - 1), k = b.length - 1;
    if (!PAIR[L]) return;
    while (k > 0 && b.charAt(k - 1) === L) k--;
    var run = b.length - k, r = run >= 2 ? runFix(L, run, true) : null;
    if (r == null) return;
    converting = true;
    try { c.put(run, r); } finally { converting = false; }
    if (cur) schedule(300);
  }
  // pasted text from old Kanz documents is converted too
  document.addEventListener("paste", function (e) {
    var t = e.composedPath()[0];
    if (!useKanz || !cur || !(cur.el === t || (cur.el.contains && cur.el.contains(t))) || !e.clipboardData) return;
    var txt = e.clipboardData.getData("text/plain");
    if (!txt || !AR.test(txt) || !hasKanz(txt)) return;
    e.preventDefault();
    try { document.execCommand("insertText", false, kanzText(txt)); } catch (x) {}
  }, true);

  /* page events */
  document.addEventListener("focusin", function (e) { attach(e.composedPath()[0]); }, true);
  document.addEventListener("focusout", function () {
    setTimeout(function () {
      var a = deepActive();
      if (cur && a !== cur.el && !(cur.el.contains && cur.el.contains(a))) detach();
    }, 150);
  }, true);
  document.addEventListener("input", function (e) {
    var t = e.composedPath()[0];
    if (converting) return;
    if (!cur) attach(t);
    if (!cur) return;
    if (useKanz && !e.isComposing && e.inputType === "insertText" && e.data && (cur.el === t || (cur.el.contains && cur.el.contains(t)))) liveKanz(e.data);
    if (cur.el === t || (cur.el.contains && cur.el.contains(t))) { if (!card.hidden) closeCard(); draw(); schedule(600); }
  }, true);
  document.addEventListener("mouseup", function (e) {
    var f = cur;
    if (!f || !f.issues.length) return;
    var path = e.composedPath(), t = path[0];
    if (path.indexOf(host) >= 0) return; // a click on our own card or badge
    if (!(f.el === t || (f.el.contains && f.el.contains(t)))) { if (!card.hidden) { closeCard(); draw(); } return; }
    for (var i = 0; i < rects.length; i++) {
      for (var k = 0; k < rects[i].length; k++) {
        var q = rects[i][k];
        if (e.clientX >= q.left - 1 && e.clientX <= q.right + 1 && e.clientY >= q.top - 2 && e.clientY <= q.bottom + 3) { openCard(i); return; }
      }
    }
    if (!card.hidden) { closeCard(); draw(); }
  }, true);
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && card && !card.hidden) { closeCard(); draw(); }
  }, true);
  window.addEventListener("scroll", function () { if (cur) { draw(); if (card && !card.hidden && cur.active >= 0) place(cur.active); } }, true);
  window.addEventListener("resize", function () { if (cur) draw(); });

  if (document.readyState !== "loading") attach(deepActive());
})();
