// TEMPORARY: one-off seed endpoint to load GaamoNames city names into Lisanly's
// own database (separate from this site's TURSO_DATABASE_URL/TURSO_AUTH_TOKEN).
// Gated by LISANLY_GAAMO_SEED_SECRET so it is safe to sit on production for the
// short time this takes. Remove this file, its vercel.json entries, and the
// LISANLY_GAAMO_SEED_SECRET env var once the seed has run and been verified --
// nothing permanent should sit on the live site writing to another project's
// database (same rule the earlier, now-removed lisanly-words-dump.cjs followed).
// Env: LISANLY_TURSO_DATABASE_URL, LISANLY_TURSO_AUTH_TOKEN, LISANLY_GAAMO_SEED_SECRET
"use strict";

function typedArg(v) {
  if (v === null || v === undefined) return { type: "null" };
  if (typeof v === "number") return { type: "integer", value: String(v) };
  return { type: "text", value: String(v) };
}

async function pipeline(statements) {
  const base = String(process.env.LISANLY_TURSO_DATABASE_URL || "").replace(/^libsql:\/\//, "https://").replace(/\/$/, "");
  if (!base) throw new Error("LISANLY_TURSO_DATABASE_URL is not set");
  const requests = statements.map(([sql, args]) => ({
    type: "execute",
    stmt: { sql, args: (args || []).map(typedArg) }
  }));
  requests.push({ type: "close" });
  const r = await fetch(base + "/v2/pipeline", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + (process.env.LISANLY_TURSO_AUTH_TOKEN || "") },
    body: JSON.stringify({ requests })
  });
  if (!r.ok) throw new Error("Turso HTTP " + r.status + ": " + (await r.text()).slice(0, 500));
  const j = await r.json();
  const results = j.results || [];
  for (const res of results) {
    if (res && res.type === "error") throw new Error("Turso query failed: " + JSON.stringify(res.error));
  }
  return results;
}

async function query(sql) {
  const [res] = await pipeline([[sql, []]]);
  if (!res || res.type !== "ok") throw new Error("Turso query failed: " + JSON.stringify(res && res.error));
  return res.response.result.rows.map(row => row.map(c => (c && c.value != null ? c.value : null)));
}

// Arabic-script word chars only (Lisan al-Dawat is written in Arabic-derived
// script). Strips anything else -- digits, Latin letters, punctuation like
// "()" or "-" -- so a stray "(GIDC)" or "45" from a city label never lands in
// the words table.
function wordsOf(text) {
  return String(text).match(/[\u0600-\u06FF\u0750-\u077F]+/g) || [];
}

async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  const secret = process.env.LISANLY_GAAMO_SEED_SECRET;
  if (!secret || req.headers["x-seed-secret"] !== secret) {
    return res.status(403).json({ error: "Forbidden" });
  }

  if (req.method === "GET") {
    try {
      const eng = await query("SELECT COUNT(*) FROM english");
      const wrd = await query("SELECT COUNT(*) FROM words");
      return res.status(200).json({ english_rows: +eng[0][0], word_rows: +wrd[0][0] });
    } catch (e) {
      console.error(e);
      return res.status(503).json({ error: String(e) });
    }
  }

  if (req.method !== "POST") { res.setHeader("Allow", "GET, POST"); return res.status(405).json({ error: "Use POST" }); }

  let body = req.body;
  if (typeof body === "string") { try { body = JSON.parse(body); } catch (e) { body = {}; } }
  const rows = Array.isArray(body && body.rows) ? body.rows : [];
  if (!rows.length) return res.status(400).json({ error: "No rows" });

  try {
    // english table: full English name -> full Lisan script, rank 1. Never
    // overwrites an existing (en, lisan) pair -- a real community correction
    // or an earlier run of this seed always wins.
    const engStatements = rows
      .filter(r => r && r.en && r.lisan)
      .map(r => [
        "INSERT INTO english (en, lisan, rank) VALUES (?, ?, 1) ON CONFLICT(en, lisan) DO NOTHING",
        [String(r.en).toLowerCase().trim(), String(r.lisan).trim()]
      ]);

    // words table: every individual Lisan word found in these city names, so
    // spell-check stops flagging them. freq=1 only on first insert (a brand
    // new word becomes known but lowest-priority); DO NOTHING on conflict, so
    // a word that already exists -- especially a common real word -- never
    // has its ranking skewed by place names.
    const wordSet = new Set();
    for (const r of rows) { if (r && r.lisan) wordsOf(r.lisan).forEach(w => wordSet.add(w)); }
    const wordStatements = Array.from(wordSet).map(w => [
      "INSERT INTO words (word, freq) VALUES (?, 1) ON CONFLICT(word) DO NOTHING",
      [w]
    ]);

    const CHUNK = 200;
    for (let i = 0; i < engStatements.length; i += CHUNK) {
      await pipeline(engStatements.slice(i, i + CHUNK));
    }
    for (let i = 0; i < wordStatements.length; i += CHUNK) {
      await pipeline(wordStatements.slice(i, i + CHUNK));
    }

    return res.status(200).json({
      success: true,
      english_statements: engStatements.length,
      word_statements: wordStatements.length,
      distinct_words: wordSet.size
    });
  } catch (e) {
    console.error(e);
    return res.status(500).json({ error: String(e) });
  }
}

module.exports = handler;
