// Test server for the keyboard screenshots: the real /api/lisanly/check and /api/lisanly/suggest
// code, with a tiny sample word list instead of the database. Run: node keyboard/ci/mock-api.cjs [port]
"use strict";
const http = require("http");
const path = require("path");
const E = require("../../lib/lisanly/engine.cjs");
const sample = require("./sample-words.json");

const prefer = {};
for (const [o, n] of sample.style) prefer[E.bare(o)] = n;
const checker = new E.Checker(sample.words, prefer, sample.english);

// the real /api/lisanly/suggest handler, with the sample word list in place of the database
const check = require(path.join(__dirname, "../../api/lisanly-check.cjs"));
check.getChecker = async () => checker;
const suggest = require("../../api/lisanly-suggest.cjs");

http.createServer((req, res) => {
  let data = "";
  req.on("data", c => (data += c));
  req.on("end", () => {
    try { req.body = data ? JSON.parse(data) : {}; } catch (e) { req.body = {}; }
    const out = {
      statusCode: 200,
      setHeader: (k, v) => res.setHeader(k, v),
      status(c) { this.statusCode = c; return this; },
      json(o) { res.writeHead(this.statusCode, { "Content-Type": "application/json" }); res.end(JSON.stringify(o)); }
    };
    console.log(req.method, req.url, data);
    if (req.url === "/api/lisanly/suggest") return suggest(req, out);
    if (req.url === "/api/lisanly/check") {
      const r = checker.check(String(req.body.text || ""), {});
      return out.json({ words: r.words, issues: r.issues, size: checker.size() });
    }
    out.status(404).json({ error: "not found" });
  });
}).listen(+process.argv[2] || 8787, () => console.log("mock api ready"));
