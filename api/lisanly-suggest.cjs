// Lisanly typing suggestions for the phone keyboard (and any other typing tool).
// POST /api/lisanly/suggest  {word, done?: boolean}  ->  {word, status, suggestions: [{text, kind}]}
// Only the one word being typed is sent. The word list stays in the database.
"use strict";
const { getChecker } = require("./lisanly-check.cjs");

module.exports = async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "POST") { res.setHeader("Allow", "POST"); return res.status(405).json({ error: "Use POST" }); }
  let body = req.body;
  if (typeof body === "string") { try { body = JSON.parse(body); } catch (e) { body = {}; } }
  const word = String((body && body.word) || "").slice(0, 60);
  try {
    const c = await getChecker();
    return res.status(200).json(c.typeahead(word, !!(body && body.done), 3));
  } catch (e) {
    console.error(e);
    return res.status(503).json({ error: "Dictionary unavailable" });
  }
};
