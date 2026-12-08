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
    const setsTbody = document.getElementById('awraq-sets-tbody');
    const selectAllEl = document.getElementById('awraq-select-all');
    const selectedCountEl = document.getElementById('awraq-selected-count');
    const downloadSelectedBtn = document.getElementById('awraq-download-selected');
    const previewModal = document.getElementById('awraq-preview-modal');
    const previewTitle = document.getElementById('awraq-preview-title');
    const previewFrame = document.getElementById('awraq-preview-frame');
    const previewClose = document.getElementById('awraq-preview-close');

    let selectedFile = null;
    let lastResultData = null;
    let previewObjectUrl = null;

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

    function downloadBlob(blob, filename) {
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(() => URL.revokeObjectURL(url), 5000);
    }

    function downloadBase64Pdf(b64, filename) {
        downloadBlob(b64ToBlob(b64, 'application/pdf'), filename);
    }

    function openPreview(b64, title) {
        if (previewObjectUrl) {
            URL.revokeObjectURL(previewObjectUrl);
            previewObjectUrl = null;
        }
        const blob = b64ToBlob(b64, 'application/pdf');
        previewObjectUrl = URL.createObjectURL(blob);
        previewTitle.textContent = title;
        previewFrame.src = previewObjectUrl;
        previewModal.classList.remove('hidden');
    }

    function closePreview() {
        previewModal.classList.add('hidden');
        previewFrame.src = 'about:blank';
        if (previewObjectUrl) {
            URL.revokeObjectURL(previewObjectUrl);
            previewObjectUrl = null;
        }
    }

    previewClose.addEventListener('click', closePreview);
    previewModal.addEventListener('click', (e) => {
        if (e.target === previewModal) closePreview();
    });

    function baseName(filename) {
        return (filename || 'document').replace(/\.pdf$/i, '').replace(/[^a-zA-Z0-9_-]+/g, '_');
    }

    function fileButtonGroup(label, b64, filename, extraClass) {
        const wrap = document.createElement('span');
        wrap.className = `inline-flex items-center rounded-lg overflow-hidden border ${extraClass || 'border-[#d6cbba] bg-white'}`;

        const eyeBtn = document.createElement('button');
        eyeBtn.type = 'button';
        eyeBtn.title = `Preview ${label}`;
        eyeBtn.className = 'px-2 py-1.5 hover:bg-black/5 text-slate-600';
        eyeBtn.innerHTML = '<i class="fa-solid fa-eye text-[11px]"></i>';
        eyeBtn.addEventListener('click', () => openPreview(b64, filename));
        wrap.appendChild(eyeBtn);

        const dlBtn = document.createElement('button');
        dlBtn.type = 'button';
        dlBtn.title = `Download ${label}`;
        dlBtn.className = 'px-2 py-1.5 hover:bg-black/5 text-slate-600 border-l border-[#d6cbba] flex items-center gap-1 text-[11px] font-semibold';
        dlBtn.innerHTML = `<i class="fa-solid fa-download"></i><span>${label}</span>`;
        dlBtn.addEventListener('click', () => downloadBase64Pdf(b64, filename));
        wrap.appendChild(dlBtn);

        return wrap;
    }

    function updateSelectionUI() {
        const checkboxes = Array.from(setsTbody.querySelectorAll('.awraq-set-check'));
        const checked = checkboxes.filter((c) => c.checked);
        selectedCountEl.textContent = `${checked.length} selected`;
        downloadSelectedBtn.disabled = checked.length === 0;
        selectAllEl.checked = checkboxes.length > 0 && checked.length === checkboxes.length;
        selectAllEl.indeterminate = checked.length > 0 && checked.length < checkboxes.length;
    }

    selectAllEl.addEventListener('change', () => {
        setsTbody.querySelectorAll('.awraq-set-check').forEach((c) => { c.checked = selectAllEl.checked; });
        updateSelectionUI();
    });

    downloadSelectedBtn.addEventListener('click', async () => {
        if (!lastResultData || typeof JSZip === 'undefined') {
            showError('ZIP support failed to load. Please refresh the page and try again.');
            return;
        }
        const checked = Array.from(setsTbody.querySelectorAll('.awraq-set-check')).filter((c) => c.checked);
        if (checked.length === 0) return;

        const originalLabel = downloadSelectedBtn.innerHTML;
        downloadSelectedBtn.disabled = true;
        downloadSelectedBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i><span>Zipping&hellip;</span>';

        try {
            const base = baseName(lastResultData.filename);
            const totalSets = lastResultData.num_sets;
            const padTotal = String(totalSets).padStart(2, '0');
            const zip = new JSZip();

            checked.forEach((cb) => {
                const s = lastResultData.sets[Number(cb.dataset.setArrayIndex)];
                const padNum = String(s.set_index).padStart(2, '0');
                zip.file(`Awraq_${base}_Set_${padNum}_of_${padTotal}.pdf`, s.combined_pdf_base64, { base64: true });
                if (s.fronts_pdf_base64) {
                    zip.file(`Awraq_${base}_Set_${padNum}_of_${padTotal}_FRONTS.pdf`, s.fronts_pdf_base64, { base64: true });
                    zip.file(`Awraq_${base}_Set_${padNum}_of_${padTotal}_BACKS.pdf`, s.backs_pdf_base64, { base64: true });
                }
            });

            const zipBlob = await zip.generateAsync({ type: 'blob' });
            downloadBlob(zipBlob, `Awraq_${base}_sets.zip`);
        } catch (err) {
            showError('Could not build the ZIP file: ' + (err.message || String(err)));
        } finally {
            downloadSelectedBtn.innerHTML = originalLabel;
            updateSelectionUI();
        }
    });

    function renderResults(data) {
        lastResultData = data;
        const base = baseName(data.filename);
        const totalSets = data.num_sets;

        summaryEl.innerHTML = `
            <div class="flex flex-wrap gap-4 text-xs sm:text-sm">
                <span><b>${data.total_source_pages}</b> source pages</span>
                <span><b>${totalSets}</b> sets generated</span>
                <span>Final page: <b>${data.final_size}</b> &middot; Printed on <b>${data.sheet_size}</b> sheets</span>
                <span><b>${data.pages_per_set}</b> pages per set (nominal)</span>
            </div>`;

        setsTbody.innerHTML = '';

        data.sets.forEach((s, idx) => {
            const padNum = String(s.set_index).padStart(2, '0');
            const padTotal = String(totalSets).padStart(2, '0');

            const row = document.createElement('tr');
            row.className = idx % 2 === 0 ? 'bg-white' : 'bg-[#faf7f2]/60';

            const checkTd = document.createElement('td');
            checkTd.className = 'px-3 py-2 align-top';
            const checkbox = document.createElement('input');
            checkbox.type = 'checkbox';
            checkbox.className = 'awraq-set-check rounded border-[#d6cbba]';
            checkbox.dataset.setArrayIndex = String(idx);
            checkbox.addEventListener('change', updateSelectionUI);
            checkTd.appendChild(checkbox);
            row.appendChild(checkTd);

            const setTd = document.createElement('td');
            setTd.className = 'px-3 py-2 align-top font-bold text-[#1b2430] whitespace-nowrap';
            setTd.textContent = `Set ${padNum}`;
            row.appendChild(setTd);

            let blankNote = '';
            if (s.blank_pages_added > 0) {
                blankNote = ` <span class="text-amber-700">(+${s.blank_pages_added} blank)</span>`;
            }
            const pagesTd = document.createElement('td');
            pagesTd.className = 'px-3 py-2 align-top text-slate-600 hidden sm:table-cell whitespace-nowrap';
            pagesTd.innerHTML = `${s.page_start}&ndash;${s.page_end}${blankNote}`;
            row.appendChild(pagesTd);

            const sheetsTd = document.createElement('td');
            sheetsTd.className = 'px-3 py-2 align-top text-slate-600 hidden sm:table-cell whitespace-nowrap';
            sheetsTd.textContent = `${s.sheet_count} (${s.total_set_pages}p)`;
            row.appendChild(sheetsTd);

            const filesTd = document.createElement('td');
            filesTd.className = 'px-3 py-2 align-top';
            const filesWrap = document.createElement('div');
            filesWrap.className = 'flex items-center gap-1.5 flex-wrap';

            filesWrap.appendChild(fileButtonGroup(
                'Combined', s.combined_pdf_base64,
                `Awraq_${base}_Set_${padNum}_of_${padTotal}.pdf`,
                'border-emerald-700 bg-emerald-50 text-emerald-800'
            ));

            if (s.fronts_pdf_base64) {
                filesWrap.appendChild(fileButtonGroup(
                    'Fronts', s.fronts_pdf_base64,
                    `Awraq_${base}_Set_${padNum}_of_${padTotal}_FRONTS.pdf`
                ));
                filesWrap.appendChild(fileButtonGroup(
                    'Backs', s.backs_pdf_base64,
                    `Awraq_${base}_Set_${padNum}_of_${padTotal}_BACKS.pdf`
                ));
            }
            filesTd.appendChild(filesWrap);
            row.appendChild(filesTd);

            setsTbody.appendChild(row);
        });

        updateSelectionUI();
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
