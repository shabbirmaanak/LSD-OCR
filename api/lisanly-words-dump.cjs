// Temporary, one-time maintenance endpoint: pages through Lisanly's `words` table
// (word, freq) so the Phonetic typing tool's dictionary can be seeded with guessed
// English spellings for Lisanly's known-good Lisan al-Dawat vocabulary. Read-only,
// and gated by a secret header so it is never publicly readable - safe to delete
// once that one-time seeding job is done.
// GET /api/lisanly/words-dump?limit=2000&offset=0   header: x-seed-secret: <LISANLY_SEED_SECRET>
"use strict";
const { query } = require("./lisanly-check.cjs");

module.exports = async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  const secret = req.headers["x-seed-secret"];
  if (!process.env.LISANLY_SEED_SECRET || secret !== process.env.LISANLY_SEED_SECRET) {
    return res.status(401).json({ error: "unauthorized" });
  }
  const q = req.query || {};
  const limit = Math.max(1, Math.min(5000, parseInt(q.limit, 10) || 2000));
  const offset = Math.max(0, parseInt(q.offset, 10) || 0);
  try {
    const [rows, totalRow] = await Promise.all([
      query(`SELECT word, freq FROM words ORDER BY freq DESC, word LIMIT ${limit} OFFSET ${offset}`),
      query("SELECT COUNT(*) FROM words")
    ]);
    return res.status(200).json({ words: rows, limit, offset, total: +totalRow[0][0] });
  } catch (e) {
    console.error(e);
    return res.status(503).json({ error: "db error" });
  }
};
