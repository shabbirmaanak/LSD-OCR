/* Arabic words from the Quran that Lisanly accepts as correct, beyond the exact forms in the text:
   - each word without its joined prefixes (وَالْمَيْسِرِ -> الميسر, ميسر; بِبَكَّةَ -> بكة)
   - spellings with plain alef for hamza alef (إبراهيم -> ابراهيم)
   - names: Ambiya, surahs, days of the week, Hijri months.
   names() are also offered as spelling suggestions; words() are only accepted. */
"use strict";
const QURAN = require("./data/quran.json");
const HAR = /[ً-ٰٟـۖ-ۭ]/g;
const WORD = /[ء-ٰٟ-ۓۖ-ۭ]+/g;
const bare = w => w.replace(HAR, "").replace(/ٱ/g, "ا");
const plainAlef = w => w.replace(/[أإآ]/g, "ا");

const AMBIYA = "آدم إدريس نوح هود صالح إبراهيم لوط إسماعيل إسحاق يعقوب يوسف أيوب شعيب موسى هارون داود سليمان إلياس اليسع يونس زكريا يحيى عيسى محمد أحمد لقمان عزير مريم ذوالكفل ذوالقرنين";
const DAYS = "السبت الأحد الاثنين الثلاثاء الأربعاء الخميس الجمعة";
const MONTHS = "محرم المحرم صفر ربيع الأول الآخر جمادى الأولى رجب شعبان رمضان شوال القعدة الحجة";
const QDAYS = "القيامة الدين الحساب الفصل البعث التغابن الآزفة الحاقة الطامة الصاخة الغاشية القارعة الواقعة الخلود الخروج التلاق الجمع الحسرة";

function stems(w) {
  const out = [w];
  const m = w.match(/^(و|ف)?(ب|ك|ل)?(ال|ل(?=ل))?(.+)$/);
  if (m && m[4].length >= 2) {
    const core = m[4], al = m[3] === "ال" || m[3] === "ل" ? "ال" + core : null;
    if (core.length >= 3) out.push(core);
    if (al) out.push(al);
    if (m[1] && !m[2] && !m[3]) out.push(w.slice(1));
  }
  return out;
}

let cache = null;
function build() {
  if (cache) return cache;
  const words = new Set(), names = new Set();
  const add = (set, w) => { set.add(w); set.add(plainAlef(w)); };
  for (const a of QURAN.ayat) for (const t of a[2].match(WORD) || []) for (const s of stems(bare(t))) add(words, s);
  for (const n of (AMBIYA + " " + DAYS + " " + MONTHS + " " + QDAYS).split(/\s+/)) add(names, n);
  for (const s of QURAN.suras) for (const p of s.split(/\s+/)) { add(names, bare(p)); if (/^ال/.test(bare(p))) add(names, bare(p).slice(2)); }
  for (const n of names) words.delete(n);
  cache = { words: Array.from(words), names: Array.from(names).filter(n => n.length >= 2) };
  return cache;
}
module.exports = { words: () => build().words, names: () => build().names, stems };
