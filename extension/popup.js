/* Lisanly extension: toolbar popup */
(function () {
  "use strict";
  var B = typeof browser !== "undefined" ? browser : chrome;
  function $(id) { return document.getElementById(id); }
  var hostName = "";

  B.runtime.sendMessage({ type: "status" }).then(function (r) {
    var s = $("status");
    if (r && r.size) { s.className = "ok"; s.textContent = "Connected. " + r.size.toLocaleString() + " words in the dictionary."; }
    else { s.className = "bad"; s.textContent = "Can't reach Lisanly: " + ((r && r.error) || "no answer") + "."; }
  }, function () { $("status").className = "bad"; $("status").textContent = "Can't reach Lisanly."; });

  function render(s) {
    var off = s.offSites || [];
    $("en").checked = s.enabled !== false;
    $("font").checked = s.font !== false;
    $("kanz").checked = s.kanz !== false;
    $("panel").checked = s.panel !== false;
    $("font").disabled = $("kanz").disabled = $("panel").disabled = s.enabled === false;
    $("site").checked = off.indexOf(hostName) < 0;
    $("site").disabled = !hostName || s.enabled === false;
    var k = s.known || [];
    $("none").hidden = k.length > 0;
    $("mine").innerHTML = "";
    k.forEach(function (w) {
      var span = document.createElement("span"), b = document.createElement("button");
      span.textContent = w;
      b.textContent = "×"; b.title = "Remove"; b.setAttribute("aria-label", "Remove " + w);
      b.onclick = function () { B.storage.sync.set({ known: k.filter(function (x) { return x !== w; }) }).then(load); };
      span.appendChild(b);
      $("mine").appendChild(span);
    });
  }
  function load() { return B.storage.sync.get(["enabled", "offSites", "known", "font", "kanz", "panel"]).then(render); }

  B.tabs.query({ active: true, currentWindow: true }).then(function (tabs) {
    try { var u = new URL(tabs[0].url); if (/^https?:$/.test(u.protocol)) hostName = u.hostname; } catch (e) {}
    $("host").textContent = hostName || "this page";
    if (!hostName) $("siteRow").hidden = true;
    load();
  });

  $("en").onchange = function () { B.storage.sync.set({ enabled: this.checked }).then(load); };
  $("font").onchange = function () { B.storage.sync.set({ font: this.checked }).then(load); };
  $("panel").onchange = function () { B.storage.sync.set({ panel: this.checked }).then(load); };
  $("kanz").onchange = function () { B.storage.sync.set({ kanz: this.checked }).then(load); };
  $("site").onchange = function () {
    var want = this.checked;
    B.storage.sync.get("offSites").then(function (s) {
      var off = (s.offSites || []).filter(function (h) { return h !== hostName; });
      if (!want) off.push(hostName);
      return B.storage.sync.set({ offSites: off });
    }).then(load);
  };
})();
