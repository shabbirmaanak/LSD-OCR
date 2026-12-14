/* Lisanly quote finder: Quran ayats and Raudat e Hadiyah kalam.
   As someone types the words of an ayat or a kalam (in Arabic letters, or in Roman
   letters like "innal ladhina amanu"), this finds which ones they are writing,
   so the exact text can be inserted with its reference. No DOM, no network.

   items: [{id, src, text, key?, rank?, minLen?, rate?, ...anything else to send back}]
     key: text to match on (default text); rank: lower wins ties and duplicates;
     minLen / minLenRoman / rate: stricter rules for one text (minimum letters typed, share of letters allowed wrong)
   find(snippet) looks at the end of snippet (the words just before the cursor) and returns
   {start, end, mode: "arabic"|"roman", matches: [{item, errors, exact}], more} or null. */
(function (root) {
  "use strict";

  var HAR = /[ً-ٰٟـۖ-ۭ]/g;
  var TAN = /[ً-ٍ]/g; // tanween: read as a final n
  var FOLD = { "ک": "ك", "ی": "ي", "ى": "ي", "ے": "ي", "ئ": "ي", "ہ": "ه", "ھ": "ه", "ۀ": "ه", "ة": "ه", "ۃ": "ه",
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ؤ": "و", "ء": "" };
  var ARW = /[ء-غف-يٱ-ۓەۺ-ۿ]+/g;

  /* Arabic letters without harakat, one spelling per letter family, no spaces */
  function arKey(s) {
    var w = String(s).replace(HAR, ""), out = "";
    for (var c of w) { var f = c in FOLD ? FOLD[c] : c; if (/[ء-ۿ]/.test(f)) out += f; }
    return out;
  }

  /* Roman sound sketch: consonants only, doubled letters once.
     The same sketch is made from Arabic text, so "innal ladhina amanu" meets "إِنَّ الَّذِينَ آمَنُوا". */
  var AR2R = { "ب": "b", "پ": "b", "ت": "t", "ط": "t", "ٹ": "t", "ث": "s", "س": "s", "ص": "s", "ج": "j", "چ": "j",
    "ح": "h", "ه": "h", "ھ": "h", "ہ": "h", "خ": "k", "غ": "k", "ق": "k", "ك": "k", "ک": "k", "گ": "k",
    "د": "d", "ڈ": "d", "ذ": "d", "ز": "d", "ض": "d", "ظ": "d", "ر": "r", "ڑ": "r", "ش": "x", "ف": "f",
    "ل": "l", "م": "m", "ن": "n", "ں": "n" };
  var SUN = "تثدذرزسشصضطظن"; // ل of "al" is not said before these
  function collapse(s) { return s.replace(/(.)\1+/g, "$1"); }
  function arRoman(word) {
    var w = String(word).replace(TAN, "ن").replace(HAR, "");
    w = w.replace(/^[ٱأإآ]/, "ا");
    // al- before a sun letter: "as-salihat"; but allathi / allati keep the l
    if (/^(و|ف|ب|ك)?ال./.test(w) && !/^(و|ف|ب|ك)?(الذ|التي|اللا|اللت|اللذ)/.test(w)) {
      var m = w.match(/^(و|ف|ب|ك)?ال(.)/);
      if (SUN.indexOf(m[2]) >= 0) w = (m[1] || "") + "ا" + w.slice((m[1] || "").length + 2);
    }
    var out = "";
    for (var c of w) if (AR2R[c]) out += AR2R[c];
    return out;
  }
  function romanKey(s) {
    var w = String(s).toLowerCase().replace(/[^a-z]/g, "").replace(/x/g, "ks");
    w = w.replace(/sh/g, "x").replace(/(th|dh|zh)/g, function (d) { return d === "th" ? "s" : "d"; })
      .replace(/kh|gh|q|c/g, "k").replace(/ph|v/g, "f").replace(/p/g, "b").replace(/z/g, "d").replace(/g/g, "j");
    return w.replace(/[aeiouwy]/g, "");
  }
  function textRoman(s) { return collapse((String(s).match(ARW) || []).map(arRoman).join("")); }

  /* letters often swapped for each other cost less */
  var GROUPS = ["سصث", "زذضظ", "تط", "هح", "قك", "دذ"], GM = {};
  GROUPS.forEach(function (g, i) { for (var c of g) (GM[c] = GM[c] || []).push(i); });
  function subCost(a, b) {
    if (a === b) return 0;
    var x = GM[a], y = GM[b];
    if (x && y) for (var i = 0; i < x.length; i++) if (y.indexOf(x[i]) >= 0) return 0.4;
    return 1;
  }
  function gapCost(c) { return "اوي".indexOf(c) >= 0 ? 0.5 : 1; }

  /* Fuzzy search of q inside t (q may start and end anywhere in t).
     Returns, for every length of q, the fewest errors of any place in t (rowMin). */
  function scan(q, t, rowMin) {
    var m = q.length, prev = new Float32Array(m + 1), cur = new Float32Array(m + 1), i, j;
    prev[0] = 0;
    for (i = 1; i <= m; i++) { prev[i] = prev[i - 1] + gapCost(q[i - 1]); rowMin[i] = prev[i]; }
    for (j = 0; j < t.length; j++) {
      var tc = t[j], tg = gapCost(tc);
      cur[0] = 0;
      for (i = 1; i <= m; i++) {
        var v = prev[i - 1] + subCost(q[i - 1], tc), d = prev[i] + tg, ins = cur[i - 1] + gapCost(q[i - 1]);
        if (d < v) v = d; if (ins < v) v = ins;
        cur[i] = v; if (v < rowMin[i]) rowMin[i] = v;
      }
      var tmp = prev; prev = cur; cur = tmp;
    }
  }

  /* 3-letter pieces of a key -> which texts hold them (an index, so a search only scans likely texts) */
  var HB = 1 << 20;
  function gh(t, i) { return ((t.charCodeAt(i) * 131 + t.charCodeAt(i + 1)) * 131 + t.charCodeAt(i + 2)) % HB; }
  function index(keys) {
    var post = new Map();
    keys.forEach(function (t, id) {
      var seen = new Set();
      for (var i = 0; i + 2 < t.length; i++) { var h = gh(t, i); if (!seen.has(h)) { seen.add(h); var l = post.get(h); if (l) l.push(id); else post.set(h, [id]); } }
    });
    return post;
  }

  function Quotes(items) {
    this.items = (items || []).map(function (it) {
      var k = it.key || it.text; // key: what to match on, when it differs from the text to insert
      return { item: it, ar: arKey(k).split("").reverse().join(""), ro: textRoman(k).split("").reverse().join("") };
    });
    this.iar = index(this.items.map(function (x) { return x.ar; }));
    this.iro = index(this.items.map(function (x) { return x.ro; }));
    this.counts = new Uint16Array(this.items.length);
  }

  var MAX_WORDS = 16;

  /* snippet: the text before the cursor (a line or two is enough) */
  Quotes.prototype.find = function (snippet, limit) {
    limit = limit || 5;
    var s = String(snippet || ""), toks = [], m, re, mode;
    var lastAr = -1, lastLa = -1;
    ARW.lastIndex = 0; while ((m = ARW.exec(s))) lastAr = m.index;
    var LA = /[A-Za-z][A-Za-z'’`\-]*/g; while ((m = LA.exec(s))) lastLa = m.index;
    if (lastAr < 0 && lastLa < 0) return null;
    mode = lastLa > lastAr ? "roman" : "arabic";
    re = mode === "roman" ? /[A-Za-z][A-Za-z'’`\-]*/g : new RegExp(ARW.source, "g");
    while ((m = re.exec(s))) toks.push({ s: m.index, e: m.index + m[0].length, w: m[0] });
    // only the run of words in this script right before the cursor
    var stop = mode === "roman" ? /[؀-ۿ.!?\n]/ : /[A-Za-z.!?\n۔]/;
    var k = toks.length - 1;
    while (k > 0 && !stop.test(s.slice(toks[k - 1].e, toks[k].s))) k--;
    toks = toks.slice(Math.max(k, toks.length - MAX_WORDS));
    if (toks.length < 2) return null;

    // key of the words, read backwards so one scan scores every "last N words"
    var parts = toks.map(function (t) { return mode === "roman" ? romanKey(t.w) : arKey(t.w); });
    var q = "", bounds = []; // bounds[n] = key length of the last n words
    for (var n = 1; n <= parts.length; n++) {
      var p = parts[parts.length - n];
      q += p.split("").reverse().join("");
      bounds[n] = q.length;
    }
    if (mode === "roman") { // doubled letters count once (innal = inal), keeping word bounds
      q = collapse(parts.join("")).split("").reverse().join("");
      for (n = 1; n <= parts.length; n++) bounds[n] = collapse(parts.slice(parts.length - n).join("")).length;
    }
    // roman sketches carry less information, so they must be longer and closer
    var minLen = mode === "roman" ? 8 : 10, rate = mode === "roman" ? 0.12 : 0.15, floor = mode === "roman" ? 0 : 1;
    function ok(n, err, it) {
      var ml = Math.max(minLen, it && (mode === "roman" ? it.minLenRoman : it.minLen) || 0), r = it && it.rate != null ? Math.min(rate, it.rate) : rate;
      return bounds[n] >= ml && err <= Math.max(it && it.rate != null ? 0 : floor, Math.floor(bounds[n] * r * 2) / 2);
    }
    // more words only count if they fit: each error costs 4 letters of credit
    function score(n, err) { return bounds[n] - 4 * err; }
    if (q.length < minLen) return null;
    // the last words (first letters of q) must share enough 3-letter pieces with a text
    var need = new Set(), g0 = Math.min(q.length, mode === "roman" ? 12 : 18);
    for (var gi = 0; gi + 2 < g0; gi++) need.add(gh(q, gi));
    var needHits = Math.max(1, need.size - 3 * Math.max(1, Math.ceil(g0 * rate)));
    var post = mode === "roman" ? this.iro : this.iar, counts = this.counts, touched = [], cand = [];
    need.forEach(function (h) { var l = post.get(h); if (l) for (var z = 0; z < l.length; z++) { if (!counts[l[z]]++) touched.push(l[z]); } });
    for (gi = 0; gi < touched.length; gi++) { if (counts[touched[gi]] >= needHits) cand.push(touched[gi]); counts[touched[gi]] = 0; }
    cand.sort(function (u, v) { return u - v; });
    var rowMin = new Float32Array(q.length + 1), hits = [], best = 0, bestScore = -1e9;
    for (var a = 0; a < cand.length; a++) {
      var x = this.items[cand[a]], t = mode === "roman" ? x.ro : x.ar;
      if (!t) continue;
      scan(q, t, rowMin);
      var errs = [];
      for (n = 2; n <= parts.length; n++) errs[n] = rowMin[bounds[n]];
      var top = 0, ts = -1e9;
      for (n = 2; n <= parts.length; n++) if (ok(n, errs[n], x.item) && score(n, errs[n]) >= ts) { top = n; ts = score(n, errs[n]); }
      if (top) { hits.push({ x: x, errs: errs }); if (ts > bestScore) { bestScore = ts; best = top; } }
    }
    if (!best) return null;
    var seenKey = new Set();
    var out = hits.filter(function (h) { return ok(best, h.errs[best], h.x.item); })
      .sort(function (u, v) { return u.errs[best] - v.errs[best] || (u.x.item.rank || 0) - (v.x.item.rank || 0); })
      .filter(function (h) { if (seenKey.has(h.x.ar)) return false; seenKey.add(h.x.ar); return true; }) // same text from two books: keep the first
      .map(function (h) { return { item: h.x.item, errors: h.errs[best], exact: h.errs[best] === 0 }; });
    if (out.length && out[0].exact) out = out.filter(function (m) { return m.exact; }); // typed exactly: drop near misses
    var first = toks[toks.length - best];
    return { start: first.s, end: toks[toks.length - 1].e, typed: s.slice(first.s, toks[toks.length - 1].e), mode: mode,
      matches: out.slice(0, limit), more: Math.max(0, out.length - limit) };
  };

  var api = { Quotes: Quotes, arKey: arKey, romanKey: romanKey, textRoman: textRoman };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.LisanlyQuotes = api;
})(typeof self !== "undefined" ? self : this);
