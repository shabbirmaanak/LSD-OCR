/**
 * Awraq Booklet Converter - frontend logic.
 * Uploads a PDF, requests imposed booklet "sets" from /api/awraq/convert,
 * and offers each generated set PDF as an individual client-side download
 * (no extra server round-trips needed to fetch each set).
 */
(function () {
    const dropZone = document.getElementById('awraq-drop-zone');
    const fileInput = document.getElementById('awraq-file-input');
    const fileNameEl = document.getElementById('awraq-file-name');
    const convertBtn = document.getElementById('btn-convert');
    const errorEl = document.getElementById('awraq-error');
    const resultsSection = document.getElementById('awraq-results');
    const summaryEl = document.getElementById('awraq-summary');
    const setsListEl = document.getElementById('awraq-sets-list');

    let selectedFile = null;

    function showError(msg) {
        errorEl.textContent = msg;
        errorEl.classList.remove('hidden');
    }

    function clearError() {
        errorEl.classList.add('hidden');
        errorEl.textContent = '';
    }

    function setFile(file) {
        if (!file) return;
        if (file.type !== 'application/pdf' && !file.name.toLowerCase().endsWith('.pdf')) {
            showError('Please choose a PDF file.');
            return;
        }
        clearError();
        selectedFile = file;
        fileNameEl.textContent = `${file.name} (${(file.size / 1024 / 1024).toFixed(2)} MB)`;
        convertBtn.disabled = false;
    }

    dropZone.addEventListener('click', () => fileInput.click());
    fileInput.addEventListener('change', (e) => setFile(e.target.files[0]));

    dropZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        dropZone.classList.add('border-[#0f4c81]');
    });
    dropZone.addEventListener('dragleave', () => {
        dropZone.classList.remove('border-[#0f4c81]');
    });
    dropZone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropZone.classList.remove('border-[#0f4c81]');
        if (e.dataTransfer.files && e.dataTransfer.files[0]) {
            setFile(e.dataTransfer.files[0]);
        }
    });

    function b64ToBlob(b64, mime) {
        const byteChars = atob(b64);
        const byteArrays = [];
        const sliceSize = 1024 * 512;
        for (let offset = 0; offset < byteChars.length; offset += sliceSize) {
            const slice = byteChars.slice(offset, offset + sliceSize);
            const bytes = new Uint8Array(slice.length);
            for (let i = 0; i < slice.length; i++) {
                bytes[i] = slice.charCodeAt(i);
            }
            byteArrays.push(bytes);
        }
        return new Blob(byteArrays, { type: mime });
    }

    function downloadBase64Pdf(b64, filename) {
        const blob = b64ToBlob(b64, 'application/pdf');
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(() => URL.revokeObjectURL(url), 5000);
    }

    function baseName(filename) {
        return (filename || 'document').replace(/\.pdf$/i, '').replace(/[^a-zA-Z0-9_-]+/g, '_');
    }

    function renderResults(data) {
        const base = baseName(data.filename);
        const totalSets = data.num_sets;

        summaryEl.innerHTML = `
            <div class="flex flex-wrap gap-4 text-xs sm:text-sm">
                <span><b>${data.total_source_pages}</b> source pages</span>
                <span><b>${totalSets}</b> sets generated</span>
                <span>Final page: <b>${data.final_size}</b> &middot; Printed on <b>${data.sheet_size}</b> sheets</span>
                <span><b>${data.pages_per_set}</b> pages per set (nominal)</span>
            </div>`;

        setsListEl.innerHTML = '';

        data.sets.forEach((s) => {
            const row = document.createElement('div');
            row.className = 'flex flex-wrap items-center justify-between gap-2 bg-[#faf7f2] border border-[#e6dfd5] rounded-xl px-3 py-2.5';

            const padNum = String(s.set_index).padStart(2, '0');
            const padTotal = String(totalSets).padStart(2, '0');

            let blankNote = '';
            if (s.blank_pages_added > 0) {
                blankNote = ` <span class="text-amber-700">(+${s.blank_pages_added} blank)</span>`;
            }

            const info = document.createElement('div');
            info.className = 'text-xs sm:text-sm text-slate-700';
            info.innerHTML = `<b>Set ${padNum}</b> &middot; Pages ${s.page_start}&ndash;${s.page_end}${blankNote} &middot; ${s.sheet_count} sheet${s.sheet_count > 1 ? 's' : ''} (${s.total_set_pages} pages)`;

            const btnWrap = document.createElement('div');
            btnWrap.className = 'flex items-center gap-1.5 flex-wrap';

            const dlCombined = document.createElement('button');
            dlCombined.className = 'bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-semibold px-3 py-1.5 rounded-lg flex items-center gap-1.5';
            dlCombined.innerHTML = '<i class="fa-solid fa-download"></i><span>Download</span>';
            dlCombined.addEventListener('click', () => {
                downloadBase64Pdf(s.combined_pdf_base64, `Awraq_${base}_Set_${padNum}_of_${padTotal}.pdf`);
            });
            btnWrap.appendChild(dlCombined);

            if (s.fronts_pdf_base64) {
                const dlFronts = document.createElement('button');
                dlFronts.className = 'bg-[#f3ede3] hover:bg-[#eae3d7] text-[#854d0e] border border-[#d6cbba] text-xs font-semibold px-3 py-1.5 rounded-lg';
                dlFronts.textContent = 'Fronts';
                dlFronts.addEventListener('click', () => {
                    downloadBase64Pdf(s.fronts_pdf_base64, `Awraq_${base}_Set_${padNum}_of_${padTotal}_FRONTS.pdf`);
                });
                btnWrap.appendChild(dlFronts);

                const dlBacks = document.createElement('button');
                dlBacks.className = 'bg-[#f3ede3] hover:bg-[#eae3d7] text-[#854d0e] border border-[#d6cbba] text-xs font-semibold px-3 py-1.5 rounded-lg';
                dlBacks.textContent = 'Backs';
                dlBacks.addEventListener('click', () => {
                    downloadBase64Pdf(s.backs_pdf_base64, `Awraq_${base}_Set_${padNum}_of_${padTotal}_BACKS.pdf`);
                });
                btnWrap.appendChild(dlBacks);
            }

            row.appendChild(info);
            row.appendChild(btnWrap);
            setsListEl.appendChild(row);
        });

        resultsSection.classList.remove('hidden');
    }

    convertBtn.addEventListener('click', async () => {
        if (!selectedFile) return;
        clearError();
        resultsSection.classList.add('hidden');

        convertBtn.disabled = true;
        const originalLabel = convertBtn.innerHTML;

        try {
            if (typeof window.__awraqBlobUpload !== 'function') {
                throw new Error('Upload module failed to load. Please refresh the page and try again.');
            }

            convertBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i><span>Uploading&hellip;</span>';

            const uploadController = new AbortController();
            const STALL_TIMEOUT_MS = 45000;
            let stallTimer = setTimeout(() => uploadController.abort(), STALL_TIMEOUT_MS);
            const resetStallTimer = () => {
                clearTimeout(stallTimer);
                stallTimer = setTimeout(() => uploadController.abort(), STALL_TIMEOUT_MS);
            };

            let blob;
            try {
                blob = await window.__awraqBlobUpload(selectedFile.name, selectedFile, {
                    access: 'public',
                    handleUploadUrl: '/api/awraq/blob-auth',
                    multipart: false,
                    abortSignal: uploadController.signal,
                    onUploadProgress: ({ percentage }) => {
                        resetStallTimer();
                        convertBtn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i><span>Uploading&hellip; ${Math.round(percentage)}%</span>`;
                    },
                });
            } catch (uploadErr) {
                if (uploadController.signal.aborted) {
                    throw new Error('Upload stalled (no progress for 45 seconds). This can happen on a weak or carrier-restricted mobile connection — please try again, ideally on Wi-Fi.');
                }
                throw uploadErr;
            } finally {
                clearTimeout(stallTimer);
            }

            convertBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i><span>Converting&hellip;</span>';

            const resp = await fetch('/api/awraq/convert', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    blob_url: blob.url,
                    filename: selectedFile.name,
                    final_size: document.getElementById('opt-final-size').value,
                    pages_per_set: Number(document.getElementById('opt-pages-per-set').value),
                    margin_mm: Number(document.getElementById('opt-margin').value),
                    gutter_mm: Number(document.getElementById('opt-gutter').value),
                    split_sides: document.getElementById('opt-split-sides').checked,
                }),
            });

            const contentType = resp.headers.get('content-type') || '';
            let data;
            if (contentType.includes('application/json')) {
                data = await resp.json();
            } else {
                await resp.text();
                throw new Error(`Conversion failed: the server returned an unexpected response (${resp.status}).`);
            }

            if (!resp.ok || !data.success) {
                throw new Error(data.detail || 'Conversion failed.');
            }

            renderResults(data);
        } catch (err) {
            showError(err.message || String(err));
        } finally {
            convertBtn.disabled = false;
            convertBtn.innerHTML = originalLabel;
        }
    });
})();
