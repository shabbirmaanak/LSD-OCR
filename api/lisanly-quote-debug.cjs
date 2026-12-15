// TEMPORARY diagnostic endpoint, removed again right after use.
// Reports how many quote-suggestion items (Quran, rozat, hadith, nasihat, qasida)
// are actually loaded, gated by a one-off secret so it isn't reachable by anyone else.
"use strict";
const { getFinder } = require("./lisanly-quote.cjs");

module.exports = async function handler(req, res) {
  const secret = process.env.LISANLY_DEBUG_SECRET;
  if (!secret || req.headers["x-debug-secret"] !== secret) {
    return res.status(404).json({});
  }
  try {
    const f = await getFinder();
    const counts = {};
    f.items.forEach(x => { const s = x.item.src; counts[s] = (counts[s] || 0) + 1; });
    const samples = {};
    ["quran", "rozat", "hadith", "nasihat", "qasida"].forEach(src => {
      const hit = f.items.find(x => x.item.src === src);
      if (hit) samples[src] = { text: hit.item.text, key: hit.item.key || null, minLen: hit.item.minLen || null, rate: hit.item.rate || null };
    });
    return res.status(200).json({ counts, total: f.items.length, samples });
  } catch (e) {
    return res.status(500).json({ error: String(e) });
  }
};
