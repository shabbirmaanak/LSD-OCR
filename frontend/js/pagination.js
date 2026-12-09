/**
 * Insert Page Numbers Tool
 * Upload a .docx or image without page numbers, configure pagination
 * options (modeled after an Illustrator "Insert Page Numbers" script
 * dialog), and download a copy with page numbers inserted.
 *
 * Only .docx and image formats are supported here: PDF/PPTX pagination
 * needs reportlab/python-pptx, which previously pushed this app's Vercel
 * serverless function over its 500MB Lambda limit (see the "Relay every
 * conversion direction" commit), so they're intentionally left out of this
 * client until they can run on a separate relay service like the existing
 * Office converter.
 */
const SUPPORTED_EXTENSIONS = ['docx', 'png', 'jpg', 'jpeg', 'webp', 'bmp', 'tiff'];
const DIGIT_MAPS = {
    eastern_arabic: '٠١٢٣٤٥٦٧٨٩'.split(''),
    persian: '۰۱۲۳۴۵۶۷۸۹'.split('')
};

const dropZone = document.getElementById('pn-drop-zone');
const fileInput = document.getElementById('pn-file-input');
const fileNameEl = document.getElementById('pn-file-name');
const optionsSection = document.getElementById('pn-options-section');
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
        showStatus(`Unsupported file type: .${ext}. Please upload a .docx or image (.png/.jpg/.webp/.bmp/.tiff) file.`, true);
        optionsSection.classList.add('hidden');
        return;
    }

    selectedFile = file;
    fileNameEl.textContent = file.name;
    hideStatus();
    resetResult();
    optionsSection.classList.remove('hidden');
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

if (btnApply) {
    btnApply.addEventListener('click', async () => {
        if (!selectedFile) {
            showStatus('No document selected.', true);
            return;
        }

        const options = getOptions();
        const originalHtml = btnApply.innerHTML;
        btnApply.disabled = true;
        btnApply.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i><span>Applying...</span>';
        hideStatus();
        resetResult();

        try {
            const formData = new FormData();
            formData.append('file', selectedFile);
            formData.append('options_json', JSON.stringify(options));

            const response = await fetch('/api/add-page-numbers', {
                method: 'POST',
                body: formData
            });

            if (!response.ok) {
                let detail = `Failed to insert page numbers (HTTP ${response.status}).`;
                const responseForText = response.clone();
                try {
                    const errData = await response.json();
                    if (errData && errData.detail) detail = errData.detail;
                } catch (_) {
                    // Response wasn't JSON (e.g. a platform-level error page,
                    // not one our own handler produced) -- fall back to its
                    // raw text so the status above isn't the only clue.
                    try {
                        const text = (await responseForText.text() || '').trim();
                        if (text) detail += ' ' + text.slice(0, 300);
                    } catch (_) { /* ignore */ }
                }
                throw new Error(detail);
            }

            const blob = await response.blob();
            const url = window.URL.createObjectURL(blob);
            const dotIdx = selectedFile.name.lastIndexOf('.');
            const baseName = dotIdx > -1 ? selectedFile.name.slice(0, dotIdx) : selectedFile.name;
            const ext = dotIdx > -1 ? selectedFile.name.slice(dotIdx) : '';

            downloadLink.href = url;
            downloadLink.download = `${baseName}_paginated${ext}`;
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
