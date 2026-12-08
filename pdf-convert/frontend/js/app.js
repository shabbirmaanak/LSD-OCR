const FORMAT_LABELS = {
  pdf: "PDF",
  docx: "Word (.docx)",
  xlsx: "Excel (.xlsx)",
  pptx: "PowerPoint (.pptx)",
  jpg: "JPG Image",
  html: "HTML",
  markdown: "Markdown",
  pdfa: "PDF/A (archival)",
};

const dropzone = document.getElementById("dropzone");
const fileInput = document.getElementById("fileInput");
const fileInfo = document.getElementById("fileInfo");
const fileNameEl = document.getElementById("fileName");
const removeFileBtn = document.getElementById("removeFile");
const targetSection = document.getElementById("targetSection");
const targetFormatSelect = document.getElementById("targetFormat");
const convertBtn = document.getElementById("convertBtn");
const statusBox = document.getElementById("statusBox");
const resultBox = document.getElementById("resultBox");
const downloadLink = document.getElementById("downloadLink");

let currentFile = null;
let supportedConversions = {};

async function loadSupportedFormats() {
  try {
    const res = await fetch("/api/formats");
    const data = await res.json();
    if (data.success) {
      supportedConversions = data.supported;
    }
  } catch (e) {
    console.error("Failed to load supported formats", e);
  }
}

function getExtension(filename) {
  const parts = filename.toLowerCase().split(".");
  return parts.length > 1 ? parts.pop() : "";
}

function showStatus(message, isError = false) {
  statusBox.textContent = message;
  statusBox.classList.remove("hidden");
  statusBox.classList.toggle("error", isError);
}

function hideStatus() {
  statusBox.classList.add("hidden");
}

function resetResult() {
  resultBox.classList.add("hidden");
}

function handleFile(file) {
  if (!file) return;
  const ext = getExtension(file.name);

  if (!supportedConversions[ext]) {
    showStatus(`Unsupported file type: .${ext}. Please upload a PDF, Word, Excel or PowerPoint file.`, true);
    return;
  }

  currentFile = file;
  fileNameEl.textContent = file.name;
  fileInfo.classList.remove("hidden");
  dropzone.classList.add("hidden");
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
}

dropzone.addEventListener("click", () => fileInput.click());

dropzone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropzone.classList.add("dragover");
});

dropzone.addEventListener("dragleave", () => {
  dropzone.classList.remove("dragover");
});

dropzone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropzone.classList.remove("dragover");
  const file = e.dataTransfer.files[0];
  handleFile(file);
});

fileInput.addEventListener("change", (e) => {
  handleFile(e.target.files[0]);
});

removeFileBtn.addEventListener("click", () => {
  currentFile = null;
  fileInput.value = "";
  fileInfo.classList.add("hidden");
  targetSection.classList.add("hidden");
  dropzone.classList.remove("hidden");
  hideStatus();
  resetResult();
});

convertBtn.addEventListener("click", async () => {
  if (!currentFile) return;

  const targetFormat = targetFormatSelect.value;
  convertBtn.disabled = true;
  resetResult();
  showStatus(`Converting ${currentFile.name} to ${FORMAT_LABELS[targetFormat] || targetFormat}...`);

  const formData = new FormData();
  formData.append("file", currentFile);
  formData.append("target_format", targetFormat);

  try {
    const res = await fetch("/api/convert", {
      method: "POST",
      body: formData,
    });

    if (!res.ok) {
      const errData = await res.json().catch(() => ({ detail: "Conversion failed." }));
      throw new Error(errData.detail || "Conversion failed.");
    }

    const blob = await res.blob();
    const disposition = res.headers.get("Content-Disposition") || "";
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
  }
});

loadSupportedFormats();
