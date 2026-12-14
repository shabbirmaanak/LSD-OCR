/* Lisanly checking engine. No DOM, no network: the same file can run on the
   server (api/check.js), in a browser extension or in an Office add-in.
   The word list is passed in; it lives in the database, never in this repo. */
(function (root) {
  "use strict";

  /* Arabic-script normalisation */
  var HAR = /[ً-ٰٟـۖ-ۭ]/g; // harakat, tatweel, Quranic marks
  function bare(w) { return w.replace(HAR, ""); }
  var SK = { "ک": "ك", "ی": "ي", "ى": "ي", "ئ": "ي", "ہ": "ه", "ۀ": "ه", "ە": "ه", "ة": "ه", "ۃ": "ه",
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ؤ": "و", "ء": "" };
  function skel(w) { return Array.from(bare(w)).map(function (c) { return c in SK ? SK[c] : c; }).join(""); }

  /* letters that are easy to confuse cost less to swap */
  var GROUPS = ["سصث", "زذضظ", "تطه", "هحھ", "اعء", "قكگ", "دڈذ", "تٹ", "رڑ", "بپ", "جچ", "يے", "نں"];
  var GM = {};
  GROUPS.forEach(function (g, i) { Array.from(g).forEach(function (c) { (GM[c] = GM[c] || []).push(i); }); });
  function sim(a, b) { return (GM[a] || []).some(function (i) { return (GM[b] || []).indexOf(i) >= 0; }); }
  function indel(c) { return "اويء".indexOf(c) >= 0 ? 0.5 : 1; }

  function dist(a, b, cap) {
    var A = Array.from(a), B = Array.from(b), n = A.length, m = B.length, i, j;
    if (Math.abs(n - m) > 2) return 99;
    var d = [];
    for (i = 0; i <= n; i++) d.push(new Array(m + 1).fill(0));
    for (i = 1; i <= n; i++) d[i][0] = d[i - 1][0] + indel(A[i - 1]);
    for (j = 1; j <= m; j++) d[0][j] = d[0][j - 1] + indel(B[j - 1]);
    for (i = 1; i <= n; i++) {
      var row = 99;
      for (j = 1; j <= m; j++) {
        var x = A[i - 1], y = B[j - 1], s = x === y ? 0 : sim(x, y) ? 0.35 : 1;
        var v = Math.min(d[i - 1][j] + indel(x), d[i][j - 1] + indel(y), d[i - 1][j - 1] + s);
        if (i > 1 && j > 1 && x === B[j - 2] && A[i - 2] === y) v = Math.min(v, d[i - 2][j - 2] + 0.6);
        d[i][j] = v; if (v < row) row = v;
      }
      if (row > cap) return 99;
    }
    return d[n][m];
  }

  var TOK = /[ء-غف-ٰٟ-ۓە-ۭۺ-ۿݐ-ݿﭐ-﷿ﹰ-ﻼ]+/g;

  /* English words typed in Latin letters ("airport", "AIR CONDITIONER", "T-Shirt") */
  var LAT = /[A-Za-z][A-Za-z']*/g, LAT_GAP = /^[ \t\-]+$/, LAT_MAX = 4;
  function enKey(s) { return String(s).toLowerCase().replace(/[’']/g, "").replace(/[\s\-]+/g, " ").trim(); }

  /* words: array of [word, count]; prefer: {olderForm: newestForm};
     english: array of [english word or phrase, Lisan spelling] (several rows per word allowed);
     arabic: array of [Arabic word, "near Lisan words, comma separated" or ""] from classical dictionaries.
     Arabic words are accepted but never offered as suggestions; one that is one letter from a
     common Lisan word gets a soft "hint" (maybe a typo of that Lisan word). */
  function Checker(words, prefer, english, arabic) {
    this.freq = new Map();
    this.prefer = prefer || {};
    var en = this.english = new Map();
    (english || []).forEach(function (r) {
      var k = enKey(r[0]), l = String(r[1] || "").trim();
      if (!k || !l) return;
      if (!en.has(k)) en.set(k, []);
      if (en.get(k).indexOf(l) < 0) en.get(k).push(l);
    });
    var self = this;
    (words || []).forEach(function (r) { var w = bare(String(r[0] || "").trim()); if (w) self.freq.set(w, (self.freq.get(w) || 0) + (+r[1] || 0)); });
    this.dict = []; this.exact = new Set(); this.bySk = new Map();
    this.freq.forEach(function (_, w) {
      var k = skel(w), e = { w: w, k: k, n: Array.from(k).length };
      self.dict.push(e); self.exact.add(w);
      if (!self.bySk.has(k)) self.bySk.set(k, []);
      self.bySk.get(k).push(e);
    });
    this.bySk.forEach(function (list) { list.sort(function (a, b) { return self.f(b.w) - self.f(a.w); }); });
    this.cache = new Map();
    var ar = this.arabic = new Map();
    (arabic || []).forEach(function (r) {
      var w = bare(String(r[0] || "").trim());
      if (!w || self.exact.has(w)) return;
      var near = String(r[1] || "").split(/[,،]/).map(function (x) { return bare(x.trim()); }).filter(function (x) { return self.exact.has(x); });
      ar.set(w, near);
    });
  }
  Checker.prototype.f = function (w) { return this.freq.get(w) || 0; };
  Checker.prototype.size = function () { return this.dict.length + this.arabic.size; };

  Checker.prototype.suggest = function (tok) {
    var k = skel(tok);
    if (this.cache.has(k)) return this.cache.get(k);
    var L = Array.from(k).length, cap = L <= 3 ? 1 : L <= 5 ? 1.4 : 1.9, out = [], self = this;
    for (var i = 0; i < this.dict.length; i++) {
      var e = this.dict[i];
      if (Math.abs(e.n - L) > 2) continue;
      var v = dist(k, e.k, cap);
      if (v <= cap) out.push([v, e]);
    }
    function score(x) { return x[0] - 0.15 * Math.log10(1 + self.f(x[1].w)); }
    out.sort(function (a, b) { return score(a) - score(b); });
    var res = out.slice(0, 4).map(function (x) { return x[1].w; });
    this.cache.set(k, res);
    return res;
  };

  function why(tok, w) {
    var a = Array.from(bare(tok)), b = Array.from(w);
    if (a.length === b.length) for (var i = 0; i < a.length; i++) if (a[i] !== b[i]) return { kind: "letter", from: a[i], to: b[i] };
    if (/[ءأإؤئآ]/.test(w) && !/[ءأإؤئآ]/.test(bare(tok))) return { kind: "hamza" };
    return { kind: "form" };
  }

  /* Finds English words and phrases (longest match first, up to 4 words) that have a Lisan spelling. */
  Checker.prototype.checkEnglish = function (text, skip) {
    var out = [], toks = [], m;
    if (!this.english.size) return out;
    LAT.lastIndex = 0;
    while ((m = LAT.exec(text))) toks.push({ s: m.index, e: m.index + m[0].length, w: m[0] });
    for (var i = 0; i < toks.length; i++) {
      var hit = null;
      for (var n = Math.min(LAT_MAX, toks.length - i); n >= 1 && !hit; n--) {
        var ok = true;
        for (var j = i + 1; j < i + n; j++) if (!LAT_GAP.test(text.slice(toks[j - 1].e, toks[j].s))) { ok = false; break; }
        if (!ok) continue;
        var phrase = text.slice(toks[i].s, toks[i + n - 1].e), k = enKey(phrase), l = this.english.get(k);
        if (!l && n === 1 && k.length > 3 && /s$/.test(k)) l = this.english.get(k.slice(0, -1)); // tickets -> ticket
        if (l) hit = { n: n, phrase: phrase, k: k, l: l };
      }
      if (!hit) continue;
      if (!skip || !skip.has(hit.k)) out.push({ start: toks[i].s, end: toks[i + hit.n - 1].e, word: hit.phrase, type: "english",
        suggestions: hit.l.slice(0, 4), reason: { kind: "english", to: hit.l[0] } });
      i += hit.n - 1;
    }
    return out;
  };

  /* opts.known: Set of words the person added; opts.ignored: Set ignored this session
     Returns issues: {start, end, word, type: "style"|"form"|"spelling"|"hint", suggestions[], reason} */
  Checker.prototype.check = function (text, opts) {
    opts = opts || {};
    var known = opts.known || new Set(), ignored = opts.ignored || new Set();
    var issues = [], words = 0, m;
    TOK.lastIndex = 0;
    while ((m = TOK.exec(text))) {
      words++;
      var tok = m[0], b = bare(tok), at = { start: m.index, end: m.index + tok.length, word: tok };
      if (known.has(b) || ignored.has(b)) continue;
      if (this.prefer[b]) { issues.push(Object.assign(at, { type: "style", suggestions: [this.prefer[b]], reason: { kind: "style", to: this.prefer[b] } })); continue; }
      if (this.exact.has(b)) continue;
      if (this.arabic.has(b)) {
        var nr = this.arabic.get(b);
        if (nr.length) issues.push(Object.assign(at, { type: "hint", suggestions: nr.slice(0, 4), reason: { kind: "arabic" } }));
        continue;
      }
      var same = this.bySk.get(skel(tok));
      if (same) issues.push(Object.assign(at, { type: "form", suggestions: same.slice(0, 4).map(function (e) { return e.w; }), reason: why(tok, same[0].w) }));
      else issues.push(Object.assign(at, { type: "spelling", suggestions: this.suggest(tok), reason: null }));
    }
    var skip = new Set(); known.forEach(function (w) { skip.add(enKey(w)); }); ignored.forEach(function (w) { skip.add(enKey(w)); });
    var eng = this.checkEnglish(text, skip);
    if (eng.length) { words += eng.length; issues = issues.concat(eng).sort(function (a, b) { return a.start - b.start; }); }
    return { words: words, issues: issues };
  };


  /* Typing suggestions for keyboards: what the word being typed could become.
     word: the letters before the cursor (Lisan or Latin). done: true when the word is finished (space typed).
     Returns {word, status: "ok"|"style"|"form"|"spelling"|"english"|"arabic"|"unknown", suggestions: [{text, kind, en?}]}
     kind: "fix" (replace a wrong word), "complete" (finish the word), "english" (Lisan spelling of an English word). */
  Checker.prototype.typeahead = function (word, done, limit) {
    limit = limit || 3;
    var w = String(word || "").trim(), out = [], seen = new Set(), self = this;
    function add(t, kind, en) { if (t && !seen.has(t) && out.length < limit) { seen.add(t); out.push(en ? { text: t, kind: kind, en: en } : { text: t, kind: kind }); } }
    if (!w) return { word: w, status: "ok", suggestions: [] };
    if (/^[A-Za-z][A-Za-z' \-]*$/.test(w)) {
      var k = enKey(w), hit = this.english.get(k) || (k.length > 3 && /s$/.test(k) ? this.english.get(k.slice(0, -1)) : null);
      if (hit) hit.forEach(function (l) { add(l, "english", k); });
      if (!done && k.length >= 2) {
        if (!this.enKeys) this.enKeys = Array.from(this.english.keys()).sort(function (a, b) { return a.length - b.length || (a < b ? -1 : 1); });
        for (var i = 0; i < this.enKeys.length && out.length < limit; i++) if (this.enKeys[i] !== k && this.enKeys[i].indexOf(k) === 0) add(this.english.get(this.enKeys[i])[0], "english", this.enKeys[i]);
      }
      return { word: w, status: out.length ? "english" : "unknown", suggestions: out };
    }
    var b = bare(w), status = "ok";
    if (this.prefer[b]) { status = "style"; add(this.prefer[b], "fix"); }
    else if (this.arabic.has(b)) { status = "arabic"; if (done) this.arabic.get(b).forEach(function (t) { add(t, "fix"); }); }
    else if (!this.exact.has(b)) {
      var same = this.bySk.get(skel(w));
      status = same ? "form" : "spelling";
      if (done || same) (same ? same.map(function (e) { return e.w; }) : this.suggest(w)).forEach(function (t) { add(t, "fix"); });
    }
    if (!done && status !== "style") {
      if (!this.byFreq) this.byFreq = this.dict.map(function (e) { return e.w; }).sort(function (x, y) { return self.f(y) - self.f(x); });
      // keep what was typed (with its harakat, e.g. اْ) and add the rest of the word
      for (var j = 0; j < this.byFreq.length && out.length < limit; j++) {
        var c = this.byFreq[j];
        if (c.length > b.length && c.indexOf(b) === 0 && !this.prefer[c]) add(w + c.slice(b.length), "complete");
      }
      if (status === "spelling" && out.length < limit) this.suggest(w).forEach(function (t) { add(t, "fix"); });
    }
    return { word: w, status: status, suggestions: out };
  };

  var api = { Checker: Checker, bare: bare, skel: skel, enKey: enKey };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.LisanlyEngine = api;
})(typeof self !== "undefined" ? self : this);
