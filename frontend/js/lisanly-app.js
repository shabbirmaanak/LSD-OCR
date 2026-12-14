/* Lisanly website: editor, underlines and suggestion cards */
(function () {
  "use strict";
  /* The word list stays on the server: text is sent to /api/lisanly/check and issues come back. */
  var HAR = /[\u064B-\u0670\u065F\u0640\u06D6-\u06ED]/g;
  function bare(w) { return w.replace(HAR, ""); }
  var EXAMPLE = "سيدنا نا دعوت ما مومنين نماذ ادا كري چھے.\nهر مؤمن نے علم نو شوق چھے، اني ماٹے کتاب پڑھے چھے.\nخدمت نو ثواپ بهوت چھے.";
  var PAIRS = [["آج", "اْج"], ["قرآن", "قراْن"], ["مأتم", "ماتم"], ["كرئيے", "كريئے"]];

  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  var store = {
    get: function (k, d) { try { var v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } },
    set: function (k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  };

  var txt = $("txt"), hl = $("hl"), notes = $("notes");
  var known = new Set(store.get("lisanly.mine", [])), ignored = new Set();
  var issues = [], active = -1, timer, history = [];

  function reason(x) {
    var r = x.reason;
    if (x.type === "english") return "English word. Write it in Lisan al-Dawat letters:";
    if (x.type === "hint") return "This is an Arabic word. Did you mean the Lisan al-Dawat word?";
    if (x.type === "style") return "The newest books write <span class=\"ar\">" + esc(r.to) + "</span>.";
    if (x.type === "form") {
      if (r.kind === "letter") return "Lisan al-Dawat writes <span class=\"ar\">" + esc(r.to) + "</span> here, not <span class=\"ar\">" + esc(r.from) + "</span>.";
      if (r.kind === "hamza") return "This word is written with a hamza.";
      return "Same word, written in a different letter form.";
    }
    return x.suggestions.length ? "Did you mean:" : "No close match. Is it a name or a new word?";
  }
  function label(x) { return x.type === "english" ? "English word" : x.type === "hint" ? "Arabic word" : x.type === "style" ? "House style" : x.type === "form" ? "Letter form" : x.suggestions.length ? "Spelling" : "Unknown word"; }

  var seq = 0, failed = false;
  function check() {
    var sent = txt.value, my = ++seq;
    store.set("lisanly.text", sent);
    if (!sent.trim()) { apply({ words: 0, issues: [] }); return; }
    fetch("/api/lisanly/check", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: sent, known: Array.from(known), ignored: Array.from(ignored) })
    }).then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || "HTTP " + r.status); return j; }); })
      .then(function (res) { if (my !== seq || txt.value !== sent) return; failed = false; apply(res); })
      .catch(function (e) { if (my !== seq) return; failed = e.message || "Could not reach Lisanly"; issues = []; paint(); });
  }
  function apply(res) {
    issues = res.issues;
    $("sW").textContent = res.words.toLocaleString();
    $("sE").textContent = issues.length.toLocaleString();
    if (res.size) $("sD").textContent = res.size.toLocaleString();
    if (active >= issues.length) active = -1;
    paint();
  }

  function paint() {
    var t = txt.value, h = "", p = 0;
    issues.forEach(function (x, i) {
      h += esc(t.slice(p, x.start)) + '<mark class="' + (x.type !== "spelling" ? "v" : "") + (i === active ? " on" : "") + '">' + esc(x.word) + "</mark>";
      p = x.end;
    });
    hl.innerHTML = h + esc(t.slice(p)) + "\n";
    $("nCount").textContent = issues.length ? issues.length + " to review" : "";
    if (failed) { notes.innerHTML = '<div class="empty"><b style="color:var(--err)">Checker offline</b>' + esc(failed) + ". Try again in a moment.</div>"; return; }
    if (!issues.length) {
      notes.innerHTML = '<div class="empty">' + (t.trim() ? "<b>All clear</b>Every word matches the dictionary and house style." : "Start typing in Lisan al-Dawat, or tap Example to see how it works.") + "</div>";
      return;
    }
    notes.innerHTML = issues.map(function (x, i) {
      var v = x.type !== "spelling";
      var s = x.suggestions.map(function (w, j) { return '<button data-i="' + i + '" data-j="' + j + '" aria-label="Replace with ' + esc(w) + '">' + esc(w) + "</button>"; }).join("");
      return '<div class="card' + (v ? " v" : "") + (i === active ? " on" : "") + '" data-c="' + i + '">' +
        '<div class="kind">' + label(x) + '</div><div class="word"><s' + (x.type === "english" ? ' dir="ltr"' : "") + '>' + esc(x.word) + '</s></div>' +
        '<p class="why">' + reason(x) + '</p><div class="sug">' + s + '</div>' +
        '<div class="acts"><button data-ig="' + i + '">Ignore</button><button data-add="' + i + '">Add to my words</button></div></div>';
    }).join("");
  }

  function fit() { txt.style.height = "auto"; txt.style.height = txt.scrollHeight + "px"; }
  function focusIssue(i, scroll) {
    active = i; paint();
    if (scroll && i >= 0) { var c = notes.querySelector('[data-c="' + i + '"]'); if (c) c.scrollIntoView({ block: "nearest" }); }
  }
  function remember() { history.push(txt.value); if (history.length > 50) history.shift(); $("bUndo").disabled = false; }
  function setText(v) { txt.value = v; fit(); active = -1; check(); }

  function replace(i, w) {
    var x = issues[i];
    remember();
    txt.focus();
    txt.setSelectionRange(x.start, x.end);
    var ok = false;
    try { ok = document.execCommand && document.execCommand("insertText", false, w); } catch (e) { ok = false; }
    if (!ok || txt.value.slice(x.start, x.start + w.length) !== w) txt.value = txt.value.slice(0, x.start) + w + txt.value.slice(x.end);
    txt.setSelectionRange(x.start + w.length, x.start + w.length);
    active = -1; fit(); check();
    flash("Fixed");
  }

  var ft;
  function flash(m) { var f = $("flash"); f.textContent = m; clearTimeout(ft); ft = setTimeout(function () { f.textContent = ""; }, 1800); }

  function showMine() {
    var el = $("mine");
    if (!known.size) { el.innerHTML = ""; return; }
    el.innerHTML = 'My words: <span class="ar">' + esc(Array.from(known).join("، ")) + '</span> <button id="bMine" style="min-height:36px;margin-inline-start:6px;font-size:13px">Clear my words</button>';
    $("bMine").onclick = function () { known.clear(); store.set("lisanly.mine", []); showMine(); check(); };
  }

  /* Quran ayats and Raudat e Hadiyah: find the one being typed before the cursor */
  var qbox = $("quote"), quote = null, qseq = 0, qtimer, qhide = "";
  function findQuote() {
    var end = txt.selectionStart, base = Math.max(0, end - 600), snip = txt.value.slice(base, end), my = ++qseq;
    if (snip.trim().length < 8) { quote = null; showQuote(); return; }
    fetch("/api/lisanly/quote", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: snip }) })
      .then(function (r) { return r.json(); })
      .then(function (j) {
        if (my !== qseq) return;
        quote = j.matches && j.matches.length && j.typed !== qhide ? Object.assign(j, { base: base }) : null;
        showQuote();
      }).catch(function () { if (my === qseq) { quote = null; showQuote(); } });
  }
  function showQuote() {
    if (!quote) { qbox.innerHTML = ""; return; }
    var many = quote.matches.length > 1;
    var NAMES = { quran: "القران الكريم", rozat: "روضة هدايات", hadith: "احاديث", nasihat: "نصائح", qasida: "قصائد" }, srcs = [];
    quote.matches.forEach(function (m) { var n = NAMES[m.src] || ""; if (srcs.indexOf(n) < 0) srcs.push(n); });
    var head = '<span class="ar">' + esc(srcs.join("، ")) + "</span>";
    var exact = quote.matches[0].exact, roman = quote.mode === "roman";
    var h = '<div class="kind">' + head + "</div>" +
      '<p class="why">' + (many ? "You may be writing one of these. Pick one to put in the exact words with the reference." :
        roman ? "You are writing this. Put in the original text with the reference?" : exact ? "You are writing this. Put in the full text with the reference?" : "Some words differ from the original. Put in the exact text?") + "</p>";
    h += quote.matches.map(function (m, i) {
      // who said or wrote it, then the meanings: each shown only when the source has one
      var mean = (m.by && m.src !== "quran" ? '<div class="qmean"><span class="ar">' + esc(m.by) + "</span></div>" : "") +
        (m.ld ? '<div class="qmean"><span class="ar">' + esc(m.ld) + "</span></div>" : "") +
        (m.en ? '<div class="qmean" dir="ltr">' + esc(m.en) + "</div>" : "");
      return '<div class="qopt"><div class="qref">' + esc(m.ref_en) + (m.exact || roman ? "" : " · differs from what you typed") +
        ' <span class="ar">(' + esc(m.ref) + ")</span></div>" +
        '<div class="qtext ar">' + esc(m.text).replace(/\n/g, "<br>") + "</div>" + mean +
        '<div class="acts"><button class="pri" data-q="' + i + '" data-r="1">Insert with reference</button><button data-q="' + i + '">Insert text only</button></div></div>';
    }).join("");
    if (quote.more) h += '<p class="qref">' + quote.more + " more matches. Keep typing to narrow it down.</p>";
    h += '<div class="acts"><button data-qx="1">Not now</button></div>';
    if (quote.matches.some(function (m) { return m.src === "quran"; })) h += '<div class="qcredit">Quran text from <a href="https://tanzil.net" target="_blank" rel="noopener">Tanzil</a>, unchanged.</div>';
    qbox.innerHTML = h;
  }
  qbox.addEventListener("click", function (e) {
    var b = e.target.closest("button"); if (!b || !quote) return;
    if (b.dataset.qx) { qhide = quote.typed; quote = null; showQuote(); return; }
    var m = quote.matches[+b.dataset.q], w = b.dataset.r ? m.insert : m.text, s = quote.base + quote.start, en = quote.base + quote.end;
    if (txt.value.slice(s, en) !== quote.typed) { findQuote(); return; }
    remember();
    txt.value = txt.value.slice(0, s) + w + txt.value.slice(en);
    txt.focus(); txt.setSelectionRange(s + w.length, s + w.length);
    quote = null; showQuote(); fit(); check(); flash("Inserted");
  });

  txt.addEventListener("input", function () { fit(); clearTimeout(timer); timer = setTimeout(check, 400); clearTimeout(qtimer); qtimer = setTimeout(findQuote, 500); });
  function caret() {
    var p = txt.selectionStart;
    var i = issues.findIndex(function (x) { return p >= x.start && p <= x.end; });
    if (i !== active) focusIssue(i, true);
  }
  txt.addEventListener("click", caret);
  txt.addEventListener("keyup", function (e) { if (e.key.indexOf("Arrow") === 0) caret(); });

  notes.addEventListener("click", function (e) {
    var b = e.target.closest("button");
    if (b && b.dataset.j != null) { var x = issues[+b.dataset.i]; replace(+b.dataset.i, x.suggestions[+b.dataset.j]); return; }
    if (b && b.dataset.ig != null) { ignored.add(bare(issues[+b.dataset.ig].word)); check(); return; }
    if (b && b.dataset.add != null) { known.add(bare(issues[+b.dataset.add].word)); store.set("lisanly.mine", Array.from(known)); showMine(); check(); flash("Added to my words"); return; }
    var c = e.target.closest(".card"); if (c) focusIssue(+c.dataset.c, false);
  });

  $("bSample").onclick = function () { remember(); setText(EXAMPLE); };
  $("bClear").onclick = function () { if (txt.value) remember(); setText(""); txt.focus(); };
  $("bUndo").onclick = function () { if (!history.length) return; setText(history.pop()); $("bUndo").disabled = !history.length; };
  $("bCopy").onclick = function () {
    var done = function () { flash("Copied"); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(txt.value).then(done, fallback); else fallback();
    function fallback() { txt.select(); try { document.execCommand("copy"); done(); } catch (e) { flash("Select the text and copy it"); } }
  };

  $("pairs").innerHTML = PAIRS.map(function (p) {
    return '<div class="pair"><div class="old"><span class="ar">' + esc(p[0]) + '</span><small>older</small></div><span class="arw" aria-hidden="true">←</span><div><span class="ar">' + esc(p[1]) + '</span><small>newest books</small></div></div>';
  }).join("");

  txt.value = store.get("lisanly.text", null) || EXAMPLE;
  fit(); check(); showMine();
  if (window.ResizeObserver) new ResizeObserver(fit).observe(txt.parentElement);
})();
