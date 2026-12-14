// Lisanly quotes: finds the Quran ayat or Raudat e Hadiyah kalam being typed.
// POST /api/lisanly/quote  {text}  (the text just before the cursor, up to 600 characters)
//   -> {start, end, typed, mode, matches: [{src, text, ref, insert, ...}], more}  or  {matches: []}
// Quran: Tanzil Quran Text (Simple 1.1), CC BY 3.0, https://tanzil.net — used verbatim, never changed.
// Raudat e Hadiyah: table rozat in Turso (optional; the Quran works without it).
"use strict";
const Q = require("../lib/lisanly/quotes.cjs");
const QURAN = require("../lib/lisanly/data/quran.json");
const { query } = require("./lisanly-check.cjs");

const BISM = "بِسْمِ اللَّهِ الرَّحْمَـٰنِ الرَّحِيمِ ";
function juzOf(s, a) {
  let j = 1;
  QURAN.juz.forEach(([js, ja], i) => { if (s > js || (s === js && a >= ja)) j = i + 1; });
  return j;
}
function quranItems() {
  return QURAN.ayat.map(([s, a, text]) => {
    const it = { src: "quran", sura: s, aya: a, juz: juzOf(s, a), sura_name: QURAN.suras[s - 1], text };
    // aya 1 of every sura but al-Fatiha carries the bismillah in this text: match without it
    if (a === 1 && s !== 1 && text.indexOf(BISM) === 0) it.key = text.slice(BISM.length);
    return it;
  });
}

// Raudat e Hadiyah numbers each speaker's sayings on their own: حديث (Rasulullah),
// كلام (Amir al-Mumineen and the A'immat), قول (the Du'aat)
function kind(by) {
  by = String(by || "");
  if (by.indexOf("رسول الله") === 0) return "حديث";
  if (/^(علي ابن ابي طالب|مولانا)/.test(by)) return "كلام";
  return "قول";
}
const NONE = /^(ما شي[ئء] للعرض|nothing to display)$/i; // the source's "no meaning" placeholder: show nothing
const meaning = t => (t && !NONE.test(String(t).trim()) ? String(t).trim() : "");
const lines = t => String(t || "").split("*").map(x => x.trim()).filter(Boolean);
const optional = sql => query(sql).catch(e => { console.error(e); return []; });

let finderPromise = null, loadedAt = 0;
const TTL = 60 * 60 * 1000;
function getFinder() {
  if (!finderPromise || Date.now() - loadedAt > TTL) {
    loadedAt = Date.now();
    const p = Promise.all([
      optional("SELECT id, book, num, said_by, arabic, ld, en FROM rozat ORDER BY id"),
      // Al-Bayan: hadith (other than Raudat e Hadiyah, which is above), nasihat (Lisan poems), qasaid (Arabic poems)
      optional("SELECT id, stated_by, arabic_text, ld_translation, english_translation, sanad FROM hadith ORDER BY id"),
      optional("SELECT sr_no, band_seq, band_text, matla_text, author, topics FROM nasihat ORDER BY sr_no"),
      optional("SELECT sr_no, band_seq, band_text, matla_text, author, mamduh FROM qasaid ORDER BY sr_no")
    ]).then(([rozat, hadith, nasihat, qasaid]) => {
      const items = quranItems();
      rozat.forEach(([id, book, num, said_by, arabic, ld, en]) =>
        items.push({ src: "rozat", rank: 1, id: +id, book: +book, num: String(num), by: said_by, text: arabic, ld: meaning(ld), en: meaning(en) }));
      hadith.forEach(([id, by, text, ld, en, sanad]) => {
        if (/^روضة/.test(sanad || "") && rozat.length) return; // already there, with its number
        items.push({ src: "hadith", rank: 2, id: +id, by, text: String(text || "").trim(), ld: meaning(ld), en: meaning(en), sanad: String(sanad || "").trim() });
      });
      // Lisan poems share many words with everyday writing: ask for a longer, near exact match
      nasihat.forEach(([id, seq, band, matla, author, topics]) =>
        items.push({ src: "nasihat", rank: 3, minLen: 18, minLenRoman: 12, rate: 0.05, id: +id, seq: +seq, text: lines(band).join("\n"), key: band, matla: String(matla || "").trim(), by: String(author || "").trim(), topics: String(topics || "").trim() }));
      // some rows name the book a bayt was taken from, not its poet: show no name for those
      const BOOK = /^(منتزع الاخبار|عيون الاخبار)\s*-\s*\d+$/;
      qasaid.forEach(([id, seq, band, matla, author, mamduh]) =>
        items.push({ src: "qasida", rank: 4, id: +id, seq: +seq, text: lines(band).join("   "), key: band, matla: lines(matla)[0] || "", by: BOOK.test(String(author || "").trim()) ? "" : String(author || "").trim(), mamduh: String(mamduh || "").trim() }));
      return new Q.Quotes(items);
    });
    p.catch(() => { if (finderPromise === p) finderPromise = null; });
    finderPromise = p;
  }
  return finderPromise;
}

function present(m) {
  const it = m.item, o = Object.assign({}, it, { errors: m.errors, exact: m.exact });
  ["key", "rank", "minLen", "minLenRoman", "rate"].forEach(k => delete o[k]);
  if (it.src === "quran") {
    o.ref = "سورة " + it.sura_name + ": " + it.aya;
    o.ref_en = "Surah " + it.sura + " (" + it.sura_name + "), ayat " + it.aya + ", juz " + it.juz;
  } else if (it.src === "rozat" || it.src === "hadith") {
    o.kind = kind(it.by);
    const en = { "حديث": "Hadith", "كلام": "Kalam", "قول": "Qawl" }[o.kind];
    if (it.src === "rozat") {
      o.ref = o.kind + " " + it.num + "، روضة هدايات " + it.book;
      o.ref_en = en + " " + it.num + ", Raudat e Hadiyah " + it.book;
    } else {
      o.ref = o.kind + (it.sanad ? "، " + it.sanad : "");
      o.ref_en = en + (it.sanad ? ", " + it.sanad : "");
    }
  } else if (it.src === "nasihat") {
    o.ref = "نصيحة: " + it.matla + "، بند " + it.seq + (it.by ? "، " + it.by : "");
    o.ref_en = "Nasihat, band " + it.seq;
  } else {
    o.ref = "قصيدة: " + it.matla + "، بيت " + it.seq + (it.by ? "، " + it.by : "");
    o.ref_en = "Qasida, bayt " + it.seq;
  }
  o.insert = it.text + " (" + o.ref + ")";
  return o;
}

async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "POST") { res.setHeader("Allow", "POST"); return res.status(405).json({ error: "Use POST" }); }
  let body = req.body;
  if (typeof body === "string") { try { body = JSON.parse(body); } catch (e) { body = {}; } }
  const text = String((body && body.text) || "").slice(-600);
  try {
    const f = await getFinder();
    const r = f.find(text, 5);
    if (!r) return res.status(200).json({ matches: [], credit: "Quran text: Tanzil, tanzil.net" });
    return res.status(200).json({ start: r.start, end: r.end, typed: r.typed, mode: r.mode, matches: r.matches.map(present), more: r.more,
      credit: "Quran text: Tanzil, tanzil.net" });
  } catch (e) {
    console.error(e);
    return res.status(503).json({ error: "Quotes unavailable" });
  }
}
module.exports = handler;
module.exports.getFinder = getFinder;
module.exports.quranWords = () => QURAN.ayat.map(a => a[2]);
