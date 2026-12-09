/**
 * Insert Page Numbers Tool
 * Upload a .docx or image without page numbers, configure pagination in a
 * dialog (modeled after an Illustrator "Insert Page Numbers" script
 * dialog), and download a copy with page numbers inserted.
 *
 * Only .docx and image formats are supported here: PDF/PPTX pagination
 * needs reportlab/python-pptx, which previously pushed this app's Vercel
 * serverless function over its 500MB Lambda limit (see the "Relay every
 * conversion direction" commit), so they're intentionally left out of this
 * client until they can run on a separate relay service like the existing
 * Office converter.
 */
document.addEventListener('DOMContentLoaded', () => {
    const btnOpen = document.getElementById('btn-add-page-numbers');
    const fileInput = document.getElementById('page-numbers-file-input');
    const modal = document.getElementById('pn-modal');
    const btnCancel = document.getElementById('pn-btn-cancel');
    const btnOk = document.getElementById('pn-btn-ok');
    const fileNameEl = document.getElementById('pn-filename');
    const previewEl = document.getElementById('pn-preview');
    const docxNoteEl = document.getElementById('pn-docx-digit-note');
    const digitStyleEl = document.getElementById('pn-digit-style');

    const SUPPORTED_EXTENSIONS = ['docx', 'png', 'jpg', 'jpeg', 'webp', 'bmp', 'tiff'];
    const DIGIT_MAPS = {
        eastern_arabic: '٠١٢٣٤٥٦٧٨٩'.split(''),
        persian: '۰۱۲۳۴۵۶۷۸۹'.split('')
    };
    let selectedFile = null;

    if (btnOpen && fileInput) {
        btnOpen.addEventListener('click', () => fileInput.click());
        fileInput.addEventListener('change', (e) => {
            const file = e.target.files && e.target.files[0];
            e.target.value = '';
            if (!file) return;

            const ext = file.name.toLowerCase().split('.').pop();
            if (!SUPPORTED_EXTENSIONS.includes(ext)) {
                alert('Unsupported file type. Please select a .docx or image (.png/.jpg/.webp/.bmp/.tiff) file to paginate.');
                return;
            }

            selectedFile = file;
            if (fileNameEl) fileNameEl.textContent = file.name;
            openModal();
        });
    }

    function updateDocxNote() {
        if (!docxNoteEl || !digitStyleEl) return;
        const isDocx = selectedFile && selectedFile.name.toLowerCase().endsWith('.docx');
        const isWesternDigits = digitStyleEl.value === 'western';
        docxNoteEl.classList.toggle('hidden', !(isDocx && !isWesternDigits));
    }

    function openModal() {
        if (!modal) return;
        modal.classList.remove('hidden');
        updateDocxNote();
        updatePreview();
    }

    function closeModal() {
        if (!modal) return;
        modal.classList.add('hidden');
    }

    if (btnCancel) {
        btnCancel.addEventListener('click', () => {
            selectedFile = null;
            closeModal();
        });
    }

    // Keep the live preview (and the Word digit-shape note) in sync with
    // every field that affects them
    if (modal) {
        modal.querySelectorAll('input, select').forEach((el) => {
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

    if (btnOk) {
        btnOk.addEventListener('click', async () => {
            if (!selectedFile) {
                alert('No document selected.');
                return;
            }

            const options = getOptions();
            const originalLabel = btnOk.textContent;
            btnOk.disabled = true;
            btnOk.textContent = 'Applying...';

            try {
                const formData = new FormData();
                formData.append('file', selectedFile);
                formData.append('options_json', JSON.stringify(options));

                const response = await fetch('/api/add-page-numbers', {
                    method: 'POST',
                    body: formData
                });

                if (!response.ok) {
                    let detail = 'Failed to insert page numbers.';
                    try {
                        const errData = await response.json();
                        detail = errData.detail || detail;
                    } catch (_) { /* ignore parse failure */ }
                    throw new Error(detail);
                }

                const blob = await response.blob();
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                const dotIdx = selectedFile.name.lastIndexOf('.');
                const baseName = dotIdx > -1 ? selectedFile.name.slice(0, dotIdx) : selectedFile.name;
                const ext = dotIdx > -1 ? selectedFile.name.slice(dotIdx) : '';
                a.download = `${baseName}_paginated${ext}`;
                document.body.appendChild(a);
                a.click();
                a.remove();
                window.URL.revokeObjectURL(url);

                const statusText = document.getElementById('status-text');
                if (statusText) statusText.textContent = 'Page numbers inserted — document downloaded.';

                selectedFile = null;
                closeModal();
            } catch (err) {
                console.error('Add page numbers error:', err);
                alert('Error inserting page numbers: ' + err.message);
            } finally {
                btnOk.disabled = false;
                btnOk.textContent = originalLabel;
            }
        });
    }
});
