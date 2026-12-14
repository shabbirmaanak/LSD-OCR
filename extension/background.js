/* Lisanly extension: background worker.
   Sends text to the Lisanly checker and hands the font to pages.
   The word list stays on the server; this extension never holds it. */
"use strict";
const B = typeof browser !== "undefined" ? browser : chrome;
const DEFAULT_API = "https://tools.iqrapedia.in";

async function apiBase() {
  const s = await B.storage.local.get("api");
  return String(s.api || DEFAULT_API).replace(/\/$/, "");
}

async function check(text, ignored) {
  const { known = [] } = await B.storage.sync.get("known");
  const r = await fetch((await apiBase()) + "/api/lisanly/check", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, known, ignored: ignored || [] })
  });
  let j = null;
  try { j = await r.json(); } catch (e) { /* not JSON: login page or outage */ }
  if (!r.ok || !j || !Array.isArray(j.issues)) throw new Error((j && j.error) || (r.status === 401 || r.status === 403 ? "The Lisanly website is still private" : "Lisanly is not responding"));
  return { issues: j.issues, size: j.size || 0 };
}

async function status() {
  const r = await fetch((await apiBase()) + "/api/lisanly/check");
  let j = null;
  try { j = await r.json(); } catch (e) {}
  if (!r.ok || !j || !j.size) throw new Error(r.status === 401 || r.status === 403 ? "The Lisanly website is still private" : "Lisanly is not responding");
  return { size: j.size };
}

let fontB64 = null;
async function font() {
  if (!fontB64) {
    const buf = new Uint8Array(await (await fetch(B.runtime.getURL("fonts/kanz-al-lulu.woff2"))).arrayBuffer());
    let s = "";
    for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
    fontB64 = btoa(s);
  }
  return { font: fontB64 };
}

B.runtime.onMessage.addListener((msg, sender, reply) => {
  const job = msg && msg.type === "check" ? check(String(msg.text || "").slice(0, 20000), msg.ignored)
    : msg && msg.type === "status" ? status()
    : msg && msg.type === "font" ? font()
    : null;
  if (!job) return false;
  job.then(reply, e => reply({ error: e.message || String(e) }));
  return true; // keep the channel open for the async reply
});
