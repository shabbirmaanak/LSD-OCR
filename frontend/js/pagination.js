/**
 * Insert Page Numbers Tool
 * Upload a .docx, PDF or image without page numbers, configure pagination
 * options (modeled after an Illustrator "Insert Page Numbers" script
 * dialog), and download a copy with page numbers inserted.
 *
 * PPTX pagination needs python-pptx, which previously pushed this app's
 * Vercel serverless function over its 500MB Lambda limit (see the "Relay
 * every conversion direction" commit), so it's intentionally left out of
 * this client until it can run on a separate relay service like the
 * existing Office converter. PDF needed no such relay: it's stamped with
 * PyMuPDF, already bundled in that same function.
 */
const SUPPORTED_EXTENSIONS = ['docx', 'pdf', 'png', 'jpg', 'jpeg', 'webp', 'bmp', 'tiff'];
const DIGIT_MAPS = {
    eastern_arabic: '٠١٢٣٤٥٦٧٨٩'.split(''),
    persian: '۰۱۲۳۴۵۶۷۸۹'.split('')
};

const dropZone = document.getElementById('pn-drop-zone');
const fileInput = document.getElementById('pn-file-input');
const fileNameEl = document.getElementById('pn-file-name');
const optionsSection = document.getElementById('pn-options-section');
const idleTips = document.getElementById('pn-idle-tips');
const previewEl = document.getElementById('pn-preview');
const docxNoteEl = document.getElementById('pn-docx-digit-note');
const digitStyleEl = document.getElementById('pn-digit-style');
const btnApply = document.getElementById('pn-btn-apply');
const statusBox = document.getElementById('pn-status-box');
const resultBox = document.getElementById('pn-result-box');
const downloadLink = document.getElementById('pn-download-link');

let selectedFile = null;

function getExtension(filename) {
    const parts = filename.toLowerCase().split('.');
    return parts.length > 1 ? parts.pop() : '';
}

function showStatus(message, isError = false) {
    statusBox.textContent = message;
    statusBox.classList.remove('hidden');
    statusBox.classList.toggle('bg-[#fde2e1]', isError);
    statusBox.classList.toggle('border-[#c0392b]/30', isError);
    statusBox.classList.toggle('text-[#a12823]', isError);
    statusBox.classList.toggle('bg-[#fff8e6]', !isError);
    statusBox.classList.toggle('border-[#d4a53a]/40', !isError);
    statusBox.classList.toggle('text-[#8a6a1e]', !isError);
}

function hideStatus() {
    statusBox.classList.add('hidden');
}

function resetResult() {
    resultBox.classList.add('hidden');
    if (downloadLink.href) {
        window.URL.revokeObjectURL(downloadLink.href);
        downloadLink.removeAttribute('href');
    }
}

function handleFile(file) {
    if (!file) return;
    const ext = getExtension(file.name);

    if (!SUPPORTED_EXTENSIONS.includes(ext)) {
        showStatus(`Unsupported file type: .${ext}. Please upload a .docx, .pdf or image (.png/.jpg/.webp/.bmp/.tiff) file.`, true);
        optionsSection.classList.add('hidden');
        if (idleTips) idleTips.classList.remove('hidden');
        return;
    }

    selectedFile = file;
    fileNameEl.textContent = file.name;
    hideStatus();
    resetResult();
    optionsSection.classList.remove('hidden');
    if (idleTips) idleTips.classList.add('hidden');
    updateDocxNote();
    updatePreview();
}

if (dropZone && fileInput) {
    dropZone.addEventListener('click', () => fileInput.click());
    fileInput.addEventListener('change', (e) => {
        const file = e.target.files && e.target.files[0];
        e.target.value = '';
        handleFile(file);
    });
    dropZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        dropZone.classList.add('border-[#1d4d90]');
    });
    dropZone.addEventListener('dragleave', () => {
        dropZone.classList.remove('border-[#1d4d90]');
    });
    dropZone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropZone.classList.remove('border-[#1d4d90]');
        const file = e.dataTransfer.files && e.dataTransfer.files[0];
        handleFile(file);
    });
}

function updateDocxNote() {
    if (!docxNoteEl || !digitStyleEl) return;
    const isDocx = selectedFile && selectedFile.name.toLowerCase().endsWith('.docx');
    const isWesternDigits = digitStyleEl.value === 'western';
    docxNoteEl.classList.toggle('hidden', !(isDocx && !isWesternDigits));
}

// Keep the live preview (and the Word digit-shape note) in sync with
// every field that affects them
if (optionsSection) {
    optionsSection.querySelectorAll('input, select').forEach((el) => {
        el.addEventListener('input', () => { updateDocxNote(); updatePreview(); });
        el.addEventListener('change', () => { updateDocxNote(); updatePreview(); });
    });
}

function getOptions() {
    const formatEl = document.querySelector('input[name="pn-format"]:checked');
    const oddEl = document.querySelector('input[name="pn-odd-placement"]:checked');
    const evenEl = document.querySelector('input[name="pn-even-placement"]:checked');

    return {
        format: formatEl ? formatEl.value : '1',
        start_from: parseInt(document.getElementById('pn-start-from').value, 10) || 1,
        margin: parseFloat(document.getElementById('pn-margin').value) || 0,
        margin_unit: document.getElementById('pn-margin-unit').value,
        text_size: parseInt(document.getElementById('pn-text-size').value, 10) || 12,
        align: document.getElementById('pn-align').value,
        odd_placement: oddEl ? oddEl.value : 'bottom',
        even_placement: evenEl ? evenEl.value : 'bottom',
        text: document.getElementById('pn-text').value || '*page*',
        skip_first_page: document.getElementById('pn-skip-first').checked,
        overwrite: document.getElementById('pn-overwrite').checked,
        digit_style: digitStyleEl ? digitStyleEl.value : 'western',
        font_name: document.getElementById('pn-font').value || ''
    };
}

function formatPageNumber(n, fmt, digitStyle) {
    const safe = Math.max(1, n);
    let s = fmt === '01' ? String(safe).padStart(2, '0') : String(safe);
    const map = DIGIT_MAPS[digitStyle];
    if (map) {
        s = s.replace(/[0-9]/g, (d) => map[Number(d)]);
    }
    return s;
}

function updatePreview() {
    if (!previewEl) return;
    const opts = getOptions();
    const pageStr = formatPageNumber(opts.start_from, opts.format, opts.digit_style);
    const totalStr = formatPageNumber(opts.start_from, opts.format, opts.digit_style);
    const text = opts.text
        .replace(/\*pages\*/gi, totalStr)
        .replace(/\*page\*/gi, pageStr);
    previewEl.textContent = `Preview: ${text}`;
}

// Vercel Serverless Functions hard-cap request AND response bodies at
// 4.5MB (confirmed live: a page-numbers request over that size came back
// 413 FUNCTION_PAYLOAD_TOO_LARGE). Anything within this margin of it goes
// through Blob storage instead -- the browser uploads straight to Blob, the
// server downloads from there and uploads the paginated result back to
// Blob too, and only URLs/JSON (never the file itself) cross the
// serverless function's request/response bodies.
const VERCEL_BODY_LIMIT_BYTES = 4.5 * 1024 * 1024;
const LARGE_FILE_THRESHOLD_BYTES = VERCEL_BODY_LIMIT_BYTES - 0.5 * 1024 * 1024; // safety margin for multipart overhead

function downloadNameFor(filename) {
    const dotIdx = filename.lastIndexOf('.');
    const baseName = dotIdx > -1 ? filename.slice(0, dotIdx) : filename;
    const ext = dotIdx > -1 ? filename.slice(dotIdx) : '';
    return `${baseName}_paginated${ext}`;
}

async function readErrorDetail(response) {
    let detail = `Failed to insert page numbers (HTTP ${response.status}).`;
    const responseForText = response.clone();
    try {
        const errData = await response.json();
        if (errData && errData.detail) detail = errData.detail;
    } catch (_) {
        // Response wasn't JSON (e.g. a platform-level error page, not one
        // our own handler produced) -- fall back to its raw text so the
        // status above isn't the only clue.
        try {
            const text = (await responseForText.text() || '').trim();
            if (text) detail += ' ' + text.slice(0, 300);
        } catch (_) { /* ignore */ }
    }
    return detail;
}

async function applyDirect(options) {
    const formData = new FormData();
    formData.append('file', selectedFile);
    formData.append('options_json', JSON.stringify(options));

    const response = await fetch('/api/add-page-numbers', {
        method: 'POST',
        body: formData
    });

    if (!response.ok) {
        throw new Error(await readErrorDetail(response));
    }

    const blob = await response.blob();
    downloadLink.href = window.URL.createObjectURL(blob);
    downloadLink.download = downloadNameFor(selectedFile.name);
}

async function applyViaBlob(options, onProgress) {
    if (typeof window.__paginationBlobUpload !== 'function') {
        throw new Error('Upload module failed to load. Please refresh the page and try again.');
    }

    onProgress('Uploading…');
    // multipart:true splits the upload into independent 8MB parts, so a
    // retry on a flaky connection only redoes one part instead of the whole
    // file from byte 0 (see the matching fix + explanation in app.js).
    const uploaded = await window.__paginationBlobUpload(selectedFile.name, selectedFile, {
        access: 'public',
        handleUploadUrl: '/api/pagination/blob-auth',
        multipart: true,
        onUploadProgress: ({ percentage }) => {
            onProgress(`Uploading… ${Math.round(percentage)}%`);
        },
    });

    onProgress('Applying…');
    const response = await fetch('/api/add-page-numbers/from-blob', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            blob_url: uploaded.url,
            filename: selectedFile.name,
            options,
        }),
    });

    if (!response.ok) {
        throw new Error(await readErrorDetail(response));
    }

    const data = await response.json();
    if (!data.success) {
        throw new Error(data.detail || 'Failed to insert page numbers.');
    }

    let blob;
    if (data.download_url) {
        onProgress('Fetching result…');
        const resultResp = await fetch(data.download_url);
        if (!resultResp.ok) {
            throw new Error(`Could not fetch the paginated file (HTTP ${resultResp.status}).`);
        }
        blob = await resultResp.blob();
    } else if (data.content_base64) {
        const binary = atob(data.content_base64);
        const bytes = new Uint8Array(binary.length);
        for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
        blob = new Blob([bytes], { type: data.media_type || 'application/octet-stream' });
    } else {
        throw new Error('Server did not return a result.');
    }

    downloadLink.href = window.URL.createObjectURL(blob);
    downloadLink.download = data.filename || downloadNameFor(selectedFile.name);
}

if (btnApply) {
    btnApply.addEventListener('click', async () => {
        if (!selectedFile) {
            showStatus('No document selected.', true);
            return;
        }

        const options = getOptions();
        const originalHtml = btnApply.innerHTML;
        btnApply.disabled = true;
        const setLabel = (text) => {
            btnApply.innerHTML = `<span class="material-symbols-outlined animate-spin" aria-hidden="true">progress_activity</span><span>${text}</span>`;
        };
        setLabel('Applying...');
        hideStatus();
        resetResult();

        try {
            if (selectedFile.size > LARGE_FILE_THRESHOLD_BYTES) {
                await applyViaBlob(options, setLabel);
            } else {
                await applyDirect(options);
            }
            resultBox.classList.remove('hidden');
        } catch (err) {
            console.error('Add page numbers error:', err);
            showStatus('Error inserting page numbers: ' + err.message, true);
        } finally {
            btnApply.disabled = false;
            btnApply.innerHTML = originalHtml;
        }
    });
}
