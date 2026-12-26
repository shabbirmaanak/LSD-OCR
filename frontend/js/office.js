const FORMAT_LABELS = {
  pdf: "PDF",
  docx: "Word (.docx)",
  xlsx: "Excel (.xlsx)",
  pptx: "PowerPoint (.pptx)",
  jpg: "JPG Image",
  html: "HTML",
  markdown: "Markdown",
};

// Conversion (especially OCR on image-only PDFs) can take minutes on a free,
// CPU-limited host, and most hosting proxies kill an HTTP request that sits
// quiet for a few minutes without any response bytes. So the file is sent
// straight to the conversion service's own job API: it starts the job and
// returns right away, and this page polls for completion instead of holding
// one long request open.
const CONVERTER_BASE_URL = "https://pdf-file-converter-lcdocr.onrender.com";
const POLL_INTERVAL_MS = 3000;
// A long poll loop (potentially 10+ minutes for a multi-page OCR job) will
// hit the occasional dropped connection or network blip. Tolerate a run of
// these before giving up, rather than ending an otherwise-fine conversion
// over one transient failure.
const MAX_CONSECUTIVE_POLL_FAILURES = 8;

const dropZone = document.getElementById("office-drop-zone");
const fileInput = document.getElementById("office-file-input");
const fileNameEl = document.getElementById("office-file-name");
const targetSection = document.getElementById("office-target-section");
const idleTips = document.getElementById("office-idle-tips");
const targetFormatSelect = document.getElementById("office-target-format");
const convertBtn = document.getElementById("office-convert-btn");
const statusBox = document.getElementById("office-status-box");
const resultBox = document.getElementById("office-result-box");
const downloadLink = document.getElementById("office-download-link");
const redirectCard = document.getElementById("office-redirect-card");
const redirectMessageEl = document.getElementById("office-redirect-message");
const legacyWarningBox = document.getElementById("office-legacy-warning");
const legacyWarningTextEl = document.getElementById("office-legacy-warning-text");

let currentFile = null;
let supportedConversions = {};
let formatsLoadPromise = null;

function loadSupportedFormats() {
  // Share one in-flight request rather than firing a new fetch every time
  // this is called (page load, plus a retry from handleFile if needed).
  if (formatsLoadPromise) return formatsLoadPromise;

  formatsLoadPromise = (async () => {
    try {
      const res = await fetch("/api/office/formats");
      const data = await res.json();
      if (data.success) {
        supportedConversions = data.supported;
        return true;
      }
    } catch (e) {
      console.error("Failed to load supported formats", e);
    }
    // Didn't actually load anything - let a later call retry instead of
    // replaying this same failure forever.
    formatsLoadPromise = null;
    return false;
  })();

  return formatsLoadPromise;
}

function getExtension(filename) {
  const parts = filename.toLowerCase().split(".");
  return parts.length > 1 ? parts.pop() : "";
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}

function showStatus(message, isError = false, isLoading = false) {
  statusBox.classList.remove("hidden");
  statusBox.classList.toggle("flex", isLoading);
  statusBox.classList.toggle("items-center", isLoading);
  statusBox.classList.toggle("gap-2", isLoading);
  statusBox.classList.toggle("bg-[#fde2e1]", isError);
  statusBox.classList.toggle("border-[#c0392b]/30", isError);
  statusBox.classList.toggle("text-[#a12823]", isError);
  statusBox.classList.toggle("bg-[#fff8e6]", !isError);
  statusBox.classList.toggle("border-[#d4a53a]/40", !isError);
  statusBox.classList.toggle("text-[#8a6a1e]", !isError);

  if (isLoading) {
    statusBox.innerHTML =
      '<span class="material-symbols-outlined animate-spin" aria-hidden="true">progress_activity</span><span>' +
      escapeHtml(message) + "</span>";
  } else {
    statusBox.textContent = message;
  }
}

function hideStatus() {
  statusBox.classList.add("hidden");
}

function resetResult() {
  resultBox.classList.add("hidden");
  redirectCard.classList.add("hidden");
  legacyWarningBox.classList.add("hidden");
}

function showRedirectCard(message) {
  redirectMessageEl.textContent = message || "";
  redirectCard.classList.remove("hidden");
}

function showLegacyWarning(message) {
  legacyWarningTextEl.textContent = message || "";
  legacyWarningBox.classList.remove("hidden");
}

// For a PDF source, asks the backend whether the file is typeset in a
// legacy Lisan al-Dawat font before handing it to the external relay (which
// has no awareness of that encoding). Returns one of:
//   { action: "relay" }                      - proceed exactly as before
//   { action: "relay_with_warning", message } - proceed, but warn first
//   { action: "redirect_converter", message } - don't call the relay at all
//   { action: "built", blob, filename }       - backend already built the
//                                               file itself (Markdown/HTML)
async function checkLegacyFontBeforeConvert(file, targetFormat) {
  const ext = getExtension(file.name);
  if (ext !== "pdf" || targetFormat === "jpg") {
    return { action: "relay" };
  }

  const formData = new FormData();
  formData.append("file", file);
  formData.append("target_format", targetFormat);

  let res;
  try {
    res = await fetch("/api/office/convert-lsd", { method: "POST", body: formData });
  } catch (e) {
    // Couldn't reach our own backend for the pre-flight check - don't block
    // the user over it, just fall back to the relay as before.
    return { action: "relay" };
  }

  if (!res.ok) {
    return { action: "relay" };
  }

  const contentType = res.headers.get("Content-Type") || "";
  if (contentType.includes("application/json")) {
    return await res.json();
  }

  // The backend built the file itself (Markdown/HTML from the decode
  // pipeline) instead of returning a JSON directive.
  const blob = await res.blob();
  const disposition = res.headers.get("Content-Disposition") || "";
  let outName = "converted_file";
  const match = disposition.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
  if (match && match[1]) {
    outName = decodeURIComponent(match[1]);
  }
  return { action: "built", blob, filename: outName };
}

async function handleFile(file) {
  if (!file) return;
  const ext = getExtension(file.name);

  if (!supportedConversions[ext]) {
    // The page-load fetch may not have finished yet (or may have failed) -
    // try once more before concluding the file type itself is unsupported.
    showStatus("Checking supported formats...", false, true);
    const loaded = await loadSupportedFormats();

    if (!loaded) {
      showStatus("Could not reach the server to check supported formats. Please refresh and try again.", true);
      return;
    }
    if (!supportedConversions[ext]) {
      showStatus(`Unsupported file type: .${ext}. Please upload a PDF, Word, Excel or PowerPoint file.`, true);
      return;
    }
  }

  currentFile = file;
  fileNameEl.textContent = file.name;
  hideStatus();
  resetResult();

  targetFormatSelect.innerHTML = "";
  supportedConversions[ext].forEach((target) => {
    const opt = document.createElement("option");
    opt.value = target;
    opt.textContent = FORMAT_LABELS[target] || target;
    targetFormatSelect.appendChild(opt);
  });

  targetSection.classList.remove("hidden");
  if (idleTips) idleTips.classList.add("hidden");
}

dropZone.addEventListener("click", () => fileInput.click());

dropZone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropZone.classList.add("border-[#1d4d90]");
});

dropZone.addEventListener("dragleave", () => {
  dropZone.classList.remove("border-[#1d4d90]");
});

dropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropZone.classList.remove("border-[#1d4d90]");
  const file = e.dataTransfer.files[0];
  handleFile(file);
});

fileInput.addEventListener("change", (e) => {
  handleFile(e.target.files[0]);
});

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function pollUntilDone(jobId) {
  const startedAt = Date.now();
  let consecutiveFailures = 0;

  while (true) {
    const elapsed = Math.round((Date.now() - startedAt) / 1000);

    let res;
    try {
      res = await fetch(`${CONVERTER_BASE_URL}/api/convert/status/${jobId}`);
    } catch (networkErr) {
      // A dropped connection or blip, not an answer from the server - retry
      // a few times before treating the job as lost.
      consecutiveFailures += 1;
      if (consecutiveFailures > MAX_CONSECUTIVE_POLL_FAILURES) {
        throw new Error("Lost connection to the conversion service. Please try again.");
      }
      showStatus(`Converting ${currentFile.name}... (${elapsed}s) Connection hiccup, retrying...`, false, true);
      await sleep(POLL_INTERVAL_MS);
      continue;
    }
    consecutiveFailures = 0;

    if (!res.ok) {
      const errData = await res.json().catch(() => ({ detail: "Lost track of the conversion job." }));
      throw new Error(errData.detail || "Lost track of the conversion job.");
    }
    const data = await res.json();

    if (data.status === "done") return;
    if (data.status === "error") throw new Error(data.error || "Conversion failed.");

    showStatus(
      `Converting ${currentFile.name}... (${elapsed}s) This can take a few minutes for ` +
        `image-based PDFs that need OCR.`,
      false,
      true
    );
    await sleep(POLL_INTERVAL_MS);
  }
}

convertBtn.addEventListener("click", async () => {
  if (!currentFile) return;

  const targetFormat = targetFormatSelect.value;
  convertBtn.disabled = true;
  convertBtn.classList.add("opacity-60");
  resetResult();
  showStatus(`Checking ${currentFile.name}...`, false, true);

  try {
    const preflight = await checkLegacyFontBeforeConvert(currentFile, targetFormat);

    if (preflight.action === "redirect_converter") {
      hideStatus();
      showRedirectCard(preflight.message);
      return;
    }

    if (preflight.action === "built") {
      const url = URL.createObjectURL(preflight.blob);
      downloadLink.href = url;
      downloadLink.download = preflight.filename;
      hideStatus();
      resultBox.classList.remove("hidden");
      return;
    }

    if (preflight.action === "relay_with_warning" && preflight.message) {
      showLegacyWarning(preflight.message);
    }

    showStatus(`Uploading ${currentFile.name}...`, false, true);

    const formData = new FormData();
    formData.append("file", currentFile);
    formData.append("target_format", targetFormat);

    const startRes = await fetch(`${CONVERTER_BASE_URL}/api/convert/start`, {
      method: "POST",
      body: formData,
    });

    if (!startRes.ok) {
      const errData = await startRes.json().catch(() => ({ detail: "Conversion failed to start." }));
      throw new Error(errData.detail || "Conversion failed to start.");
    }

    const { job_id: jobId } = await startRes.json();

    showStatus(`Converting ${currentFile.name} to ${FORMAT_LABELS[targetFormat] || targetFormat}...`, false, true);
    await pollUntilDone(jobId);

    const resultRes = await fetch(`${CONVERTER_BASE_URL}/api/convert/result/${jobId}`);
    if (!resultRes.ok) {
      const errData = await resultRes.json().catch(() => ({ detail: "Conversion failed." }));
      throw new Error(errData.detail || "Conversion failed.");
    }

    const blob = await resultRes.blob();
    const disposition = resultRes.headers.get("Content-Disposition") || "";
    let outName = "converted_file";
    const match = disposition.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
    if (match && match[1]) {
      outName = decodeURIComponent(match[1]);
    }

    const url = URL.createObjectURL(blob);
    downloadLink.href = url;
    downloadLink.download = outName;
    hideStatus();
    resultBox.classList.remove("hidden");
  } catch (e) {
    showStatus(e.message || "Conversion failed.", true);
  } finally {
    convertBtn.disabled = false;
    convertBtn.classList.remove("opacity-60");
  }
});

loadSupportedFormats();
