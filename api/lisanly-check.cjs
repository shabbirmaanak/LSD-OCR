// Lisanly spell check API. The word list lives in Turso and never goes to the browser.
// POST /api/lisanly/check  {text, known?: string[], ignored?: string[]}  ->  {words, issues}
// Env: LISANLY_TURSO_DATABASE_URL (libsql://... or https://...), LISANLY_TURSO_AUTH_TOKEN
// (Lisanly's own database, separate from this site's TURSO_DATABASE_URL/TURSO_AUTH_TOKEN.)
"use strict";
const E = require("../lib/lisanly/engine.cjs");

const MAX_CHARS = 20000;
let checkerPromise = null;
let loadedAt = 0;
const TTL = 60 * 60 * 1000; // reload words hourly so database edits show up

async function query(sql) {
  const base = String(process.env.LISANLY_TURSO_DATABASE_URL || "").replace(/^libsql:\/\//, "https://").replace(/\/$/, "");
  if (!base) throw new Error("LISANLY_TURSO_DATABASE_URL is not set");
  const r = await fetch(base + "/v2/pipeline", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + (process.env.LISANLY_TURSO_AUTH_TOKEN || "") },
    body: JSON.stringify({ requests: [{ type: "execute", stmt: { sql } }, { type: "close" }] })
  });
  if (!r.ok) throw new Error("Turso HTTP " + r.status);
  const j = await r.json();
  const res = j.results && j.results[0];
  if (!res || res.type !== "ok") throw new Error("Turso query failed: " + JSON.stringify(res && res.error));
  return res.response.result.rows.map(row => row.map(c => (c && c.value != null ? c.value : null)));
}

function getChecker() {
  if (!checkerPromise || Date.now() - loadedAt > TTL) {
    loadedAt = Date.now();
    const p = Promise.all([
      query("SELECT word, freq FROM words"),
      query("SELECT old_form, new_form FROM house_style"),
      // English words typed in Latin letters -> Lisan spelling. Optional table: the checker still works without it.
      query("SELECT en, lisan FROM english ORDER BY en, rank").catch(e => { console.error(e); return []; }),
      // Arabic words from classical dictionaries (Lisan al-Arab, al-Qamus). Optional table.
      query("SELECT word, near FROM arabic").catch(e => { console.error(e); return []; }),
      // Raudat e Hadiyah kalam: their Arabic words are correct. Optional table.
      query("SELECT arabic FROM rozat").catch(e => { console.error(e); return []; }),
      // Al-Bayan qasaid and hadith: their Arabic spellings are correct too. Optional tables.
      query("SELECT band_text FROM qasaid").catch(e => { console.error(e); return []; }),
      query("SELECT arabic_text FROM hadith").catch(e => { console.error(e); return []; })
    ]).then(([words, style, english, arabic, rozat, qasaid, hadith]) => {
      const prefer = {};
      for (const [o, n] of style) prefer[E.bare(o)] = n;
      // words of the Quran (Tanzil text, also without joined prefixes) and Raudat e Hadiyah count as correct Arabic words
      const QW = require("../lib/lisanly/quranwords.cjs");
      const quoted = new Set(QW.words());
      const add = t => { for (const w of String(t).match(/[ء-ٰٟ-ۓۖ-ۭ]+/g) || []) quoted.add(E.bare(w.replace(/[ً-ٰٟـۖ-ۭ]/g, ""))); };
      rozat.forEach(r => add(r[0]));
      qasaid.forEach(r => add(r[0]));
      hadith.forEach(r => add(r[0]));
      const ar = arabic.concat(Array.from(quoted, w => [w, ""]));
      // names of Ambiya, surahs, days and months: correct, and offered as suggestions (lowest rank)
      const known = new Set(words.map(r => r[0]));
      QW.names().forEach(n => { if (!known.has(n)) words.push([n, 1]); });
      return new E.Checker(words.map(([w, f]) => [w, +f]), prefer, english, ar);
    });
    p.catch(() => { if (checkerPromise === p) checkerPromise = null; });
    checkerPromise = p;
  }
  return checkerPromise;
}

const list = v => new Set((Array.isArray(v) ? v : []).slice(0, 5000).map(w => E.bare(String(w))));

// This function runs separately from backend/app.py and has no access to
// db.log_usage or this site's geo/hash helpers, so it asks the Python side to
// record the usage instead, forwarding the real visitor's IP header (not this
// function's own) so the admin stats attribute it correctly, and the real
// visitor's X-Anon-Id header (see frontend/js/anon-id.js) so the Python
// side's admin-device check (deliberately anon-id-only, never IP - see
// _device_hash in app.py) can actually match a registered admin device for
// this tool. Confirmed in production that dropping this header meant no
// Lisanly usage, ever, could be excluded as the site owner's own testing,
// for this tool's entire history - registering a device had no effect here
// no matter how many times it ran. Awaited (with a short timeout) rather
// than fire-and-forget: Vercel can freeze this function right after the
// response is sent, before an un-awaited call completes, which silently
// drops the log. A logging failure or timeout never affects the actual
// check response.
async function logUsage(req, units) {
  try {
    const proto = (req.headers["x-forwarded-proto"] || "https").split(",")[0];
    const host = req.headers.host;
    if (!host) return;
    const controller = new AbortController();
    const t = setTimeout(() => controller.abort(), 2000);
    await fetch(`${proto}://${host}/api/internal/log-usage`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "x-forwarded-for": req.headers["x-forwarded-for"] || req.socket?.remoteAddress || "",
        "x-anon-id": req.headers["x-anon-id"] || ""
      },
      body: JSON.stringify({ tool: "lisanly", units, unit_label: "words" }),
      signal: controller.signal
    }).catch(() => {});
    clearTimeout(t);
  } catch (e) { /* non-fatal */ }
}

async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (req.method === "GET") {
    try { const c = await getChecker(); return res.status(200).json({ size: c.size() }); }
    catch (e) { console.error(e); return res.status(503).json({ error: "Dictionary unavailable" }); }
  }
  if (req.method !== "POST") { res.setHeader("Allow", "GET, POST"); return res.status(405).json({ error: "Use POST" }); }
  let body = req.body;
  if (typeof body === "string") { try { body = JSON.parse(body); } catch (e) { body = {}; } }
  const text = String((body && body.text) || "");
  if (text.length > MAX_CHARS) return res.status(413).json({ error: "Text is too long. Check up to " + MAX_CHARS.toLocaleString() + " characters at a time." });
  try {
    const c = await getChecker();
    const out = c.check(text, { known: list(body.known), ignored: list(body.ignored) });
    await logUsage(req, out.words);
    return res.status(200).json({ words: out.words, issues: out.issues, size: c.size() });
  } catch (e) {
    console.error(e);
    return res.status(503).json({ error: "Dictionary unavailable" });
  }
}

module.exports = handler;
module.exports.getChecker = getChecker;
module.exports.query = query;
