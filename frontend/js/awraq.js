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

    let selectedFile = null;
    let lastResultData = null;
    // In a restored (post-reload) view there's no base64 in memory, so
    // building a ZIP means reading each file's bytes cross-origin from Blob
    // storage -- unreliable (CORS/expiry) in a way the per-file Download
    // buttons below aren't, since those just navigate instead of fetching.
    // Bulk ZIP is disabled in that view rather than risk a confusing failure.
    let isRestoredView = false;

    // Results only ever lived in memory, so tapping "back" after opening a
    // preview (which reloads this page) used to wipe everything -- the
    // converted sets looked gone even though they were still sitting safely
    // in storage. We keep a lightweight snapshot (metadata + preview URLs,
    // never the heavy base64 PDFs -- that could be tens of MB and blow the
    // storage quota) so a reload can restore the same results instead of
    // resetting to a blank upload form.
    const SNAPSHOT_KEY = 'awraq_last_result_v1';
    const SNAPSHOT_MAX_AGE_MS = 55 * 60 * 1000; // keep in step with the ~1h preview retention

    function saveSnapshot(data) {
        try {
            const slim = {
                filename: data.filename,
                total_source_pages: data.total_source_pages,
                final_size: data.final_size,
                sheet_size: data.sheet_size,
                pages_per_set: data.pages_per_set,
                num_sets: data.num_sets,
                saved_at: Date.now(),
                sets: data.sets.map((s) => ({
                    set_index: s.set_index,
                    page_start: s.page_start,
                    page_end: s.page_end,
                    blank_pages_added: s.blank_pages_added,
                    sheet_count: s.sheet_count,
                    total_set_pages: s.total_set_pages,
                    combined_pdf_url: s.combined_pdf_url || null,
                    fronts_pdf_url: s.fronts_pdf_url || null,
                    backs_pdf_url: s.backs_pdf_url || null,
                    has_split: !!(s.fronts_pdf_url || s.fronts_pdf_base64),
                })),
            };
            sessionStorage.setItem(SNAPSHOT_KEY, JSON.stringify(slim));
        } catch (e) {
            // sessionStorage unavailable/full -- restoring is a nicety, not required
        }
    }

    function clearSnapshot() {
        try { sessionStorage.removeItem(SNAPSHOT_KEY); } catch (e) { /* ignore */ }
    }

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

    function downloadFile(b64, previewUrl, filename) {
        if (b64) {
            downloadBlob(b64ToBlob(b64, 'application/pdf'), filename);
            return;
        }
        if (!previewUrl) {
            showError('This file is no longer available in this view. Please upload and convert again.');
            return;
        }
        // Restored view: no base64 in memory. Navigate to the Blob URL's
        // "force download" variant and let the browser handle it directly --
        // a fetch() read here would be cross-origin (Blob storage is a
        // different domain) and could be blocked by CORS, where a plain
        // navigation (same mechanism the preview button already relies on)
        // is not.
        const sep = previewUrl.includes('?') ? '&' : '?';
        const a = document.createElement('a');
        a.href = previewUrl + sep + 'download=1';
        a.rel = 'noopener';
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
    }

    function openPreview(b64, previewUrl) {
        if (previewUrl) {
            // A real HTTPS URL — opens reliably in a new tab everywhere,
            // including mobile browsers' native inline PDF viewer.
            window.open(previewUrl, '_blank', 'noopener');
            return;
        }
        // Fallback when no server-hosted preview URL is available: blob:
        // URLs only reliably load in the document that created them, so
        // navigate the current tab instead of opening a new one. The
        // back button returns here.
        const blob = b64ToBlob(b64, 'application/pdf');
        const url = URL.createObjectURL(blob);
        window.location.href = url;
    }

    function baseName(filename) {
        return (filename || 'document').replace(/\.pdf$/i, '').replace(/[^a-zA-Z0-9_-]+/g, '_');
    }

    function fileButtonGroup(label, b64, filename, previewUrl, extraClass) {
        const wrap = document.createElement('span');
        wrap.className = `inline-flex items-center rounded-lg overflow-hidden border ${extraClass || 'border-[#d6cbba] bg-white'}`;

        const eyeBtn = document.createElement('button');
        eyeBtn.type = 'button';
        eyeBtn.title = `Preview ${label}`;
        eyeBtn.className = 'px-2 py-1.5 hover:bg-black/5 text-slate-600';
        eyeBtn.innerHTML = '<span class="material-symbols-outlined text-[11px]" aria-hidden="true">visibility</span>';
        eyeBtn.addEventListener('click', () => openPreview(b64, previewUrl));
        wrap.appendChild(eyeBtn);

        const dlBtn = document.createElement('button');
        dlBtn.type = 'button';
        dlBtn.title = `Download ${label}`;
        dlBtn.className = 'px-2 py-1.5 hover:bg-black/5 text-slate-600 border-l border-[#d6cbba] flex items-center gap-1 text-[11px] font-semibold';
        dlBtn.innerHTML = `<span class="material-symbols-outlined text-[11px]" aria-hidden="true">download</span><span>${label}</span>`;
        dlBtn.addEventListener('click', () => downloadFile(b64, previewUrl, filename));
        wrap.appendChild(dlBtn);

        return wrap;
    }

    function updateSelectionUI() {
        const checkboxes = Array.from(setsTbody.querySelectorAll('.awraq-set-check'));
        const checked = checkboxes.filter((c) => c.checked);
        selectedCountEl.textContent = `${checked.length} selected`;
        downloadSelectedBtn.disabled = isRestoredView || checked.length === 0;
        downloadSelectedBtn.title = isRestoredView
            ? 'Not available after a reload -- use the individual Download buttons in each row instead, or convert again.'
            : '';
        selectAllEl.checked = checkboxes.length > 0 && checked.length === checkboxes.length;
        selectAllEl.indeterminate = checked.length > 0 && checked.length < checkboxes.length;
    }

    selectAllEl.addEventListener('change', () => {
        setsTbody.querySelectorAll('.awraq-set-check').forEach((c) => { c.checked = selectAllEl.checked; });
        updateSelectionUI();
    });

    downloadSelectedBtn.addEventListener('click', async () => {
        if (isRestoredView) return; // button is disabled in this view; guard in case it's ever re-enabled
        if (!lastResultData || typeof JSZip === 'undefined') {
            showError('ZIP support failed to load. Please refresh the page and try again.');
            return;
        }
        const checked = Array.from(setsTbody.querySelectorAll('.awraq-set-check')).filter((c) => c.checked);
        if (checked.length === 0) return;

        const originalLabel = downloadSelectedBtn.innerHTML;
        downloadSelectedBtn.disabled = true;
        downloadSelectedBtn.innerHTML = '<span class="material-symbols-outlined animate-spin" aria-hidden="true">progress_activity</span><span>Zipping&hellip;</span>';

        try {
            const base = baseName(lastResultData.filename);
            const totalSets = lastResultData.num_sets;
            const padTotal = String(totalSets).padStart(2, '0');
            const zip = new JSZip();

            // Restored (reload-recovered) results have no base64 in memory --
            // fetch those bytes from their still-live Blob preview URL instead.
            async function addToZip(name, b64, url) {
                if (b64) {
                    zip.file(name, b64, { base64: true });
                    return;
                }
                if (!url) return; // expired / never had a server copy -- skip silently, zip still has the rest
                const resp = await fetch(url);
                if (!resp.ok) return;
                zip.file(name, await resp.arrayBuffer());
            }

            await Promise.all(checked.map(async (cb) => {
                const s = lastResultData.sets[Number(cb.dataset.setArrayIndex)];
                const padNum = String(s.set_index).padStart(2, '0');
                await addToZip(`Awraq_${base}_Set_${padNum}_of_${padTotal}.pdf`, s.combined_pdf_base64, s.combined_pdf_url);
                if (s.fronts_pdf_base64 || s.has_split) {
                    await addToZip(`Awraq_${base}_Set_${padNum}_of_${padTotal}_FRONTS.pdf`, s.fronts_pdf_base64, s.fronts_pdf_url);
                    await addToZip(`Awraq_${base}_Set_${padNum}_of_${padTotal}_BACKS.pdf`, s.backs_pdf_base64, s.backs_pdf_url);
                }
            }));

            if (Object.keys(zip.files).length === 0) {
                throw new Error('Could not fetch any of the selected files for this view. Try downloading them individually instead, or convert again.');
            }

            const zipBlob = await zip.generateAsync({ type: 'blob' });
            downloadBlob(zipBlob, `Awraq_${base}_sets.zip`);
        } catch (err) {
            showError('Could not build the ZIP file: ' + (err.message || String(err)));
        } finally {
            downloadSelectedBtn.innerHTML = originalLabel;
            updateSelectionUI();
        }
    });

    function renderResults(data, opts) {
        const restored = !!(opts && opts.restored);
        isRestoredView = restored;
        lastResultData = data;
        const base = baseName(data.filename);
        const totalSets = data.num_sets;

        const restoredNotice = restored ? `
            <div class="flex items-center justify-between gap-3 flex-wrap mb-3 bg-amber-50 border border-amber-200 text-amber-800 rounded-xl px-3 py-2 text-xs">
                <span><span class="material-symbols-outlined text-[11px] mr-1" aria-hidden="true">history</span>Showing your last converted sets (links like these stay usable for about an hour).</span>
                <button type="button" id="awraq-start-new" class="shrink-0 bg-white hover:bg-amber-100 border border-amber-300 text-amber-800 font-semibold px-2.5 py-1 rounded-lg">Start a new conversion</button>
            </div>` : '';

        summaryEl.innerHTML = `
            ${restoredNotice}
            <div class="flex flex-wrap gap-4 text-xs sm:text-sm">
                <span><b>${data.total_source_pages}</b> source pages</span>
                <span><b>${totalSets}</b> sets generated</span>
                <span>Final page: <b>${data.final_size}</b> &middot; Printed on <b>${data.sheet_size}</b> sheets</span>
                <span><b>${data.pages_per_set}</b> pages per set (nominal)</span>
            </div>`;

        if (restored) {
            document.getElementById('awraq-start-new').addEventListener('click', () => {
                clearSnapshot();
                lastResultData = null;
                resultsSection.classList.add('hidden');
                summaryEl.innerHTML = '';
                setsTbody.innerHTML = '';
                clearError();
            });
        }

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
                s.combined_pdf_url,
                'border-emerald-700 bg-emerald-50 text-emerald-800'
            ));

            if (s.fronts_pdf_base64 || s.has_split) {
                filesWrap.appendChild(fileButtonGroup(
                    'Fronts', s.fronts_pdf_base64,
                    `Awraq_${base}_Set_${padNum}_of_${padTotal}_FRONTS.pdf`,
                    s.fronts_pdf_url
                ));
                filesWrap.appendChild(fileButtonGroup(
                    'Backs', s.backs_pdf_base64,
                    `Awraq_${base}_Set_${padNum}_of_${padTotal}_BACKS.pdf`,
                    s.backs_pdf_url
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

            convertBtn.innerHTML = '<span class="material-symbols-outlined animate-spin" aria-hidden="true">progress_activity</span><span>Uploading&hellip;</span>';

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
                        convertBtn.innerHTML = `<span class="material-symbols-outlined animate-spin" aria-hidden="true">progress_activity</span><span>Uploading&hellip; ${Math.round(percentage)}%</span>`;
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

            convertBtn.innerHTML = '<span class="material-symbols-outlined animate-spin" aria-hidden="true">progress_activity</span><span>Converting&hellip;</span>';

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
            saveSnapshot(data);

            // Opportunistically sweep old preview files out of Blob storage.
            // Fired off after results are already shown, not awaited, so a
            // slow or failed sweep never affects this conversion.
            fetch('/api/awraq/cleanup', { keepalive: true }).catch(() => {});
        } catch (err) {
            showError(err.message || String(err));
        } finally {
            convertBtn.disabled = false;
            convertBtn.innerHTML = originalLabel;
        }
    });

    // Restore the previous results on load, e.g. after the browser "back"
    // button brings the user back here from a preview tab/page.
    (function restoreSnapshotOnLoad() {
        let raw;
        try {
            raw = sessionStorage.getItem(SNAPSHOT_KEY);
        } catch (e) {
            return;
        }
        if (!raw) return;
        let slim;
        try {
            slim = JSON.parse(raw);
        } catch (e) {
            clearSnapshot();
            return;
        }
        if (!slim || !Array.isArray(slim.sets) || slim.sets.length === 0 ||
            Date.now() - (slim.saved_at || 0) > SNAPSHOT_MAX_AGE_MS) {
            clearSnapshot();
            return;
        }
        renderResults(slim, { restored: true });
    })();
})();
