/**
 * Batch / Folder Mode: convert many scans or multi-page PDFs in one go and
 * download the results as a single ZIP archive. Reuses the existing
 * /api/convert, /api/export-docx and /api/export-searchable-pdf endpoints
 * per file so there is nothing new on the backend to keep in sync.
 */

document.addEventListener('DOMContentLoaded', () => {
    const ACCEPTED_EXT = new Set(['docx', 'txt', 'pdf', 'png', 'jpg', 'jpeg', 'webp', 'bmp', 'tiff']);

    const modal = document.getElementById('batch-modal');
    const dropZone = document.getElementById('batch-drop-zone');
    const fileInput = document.getElementById('batch-file-input');
    const folderInput = document.getElementById('batch-folder-input');
    const listEl = document.getElementById('batch-file-list');
    const statusEl = document.getElementById('batch-status-text');
    const btnOpen = document.getElementById('btn-open-batch');
    const btnClose = document.getElementById('btn-close-batch');
    const btnChooseFiles = document.getElementById('btn-batch-choose-files');
    const btnChooseFolder = document.getElementById('btn-batch-choose-folder');
    const btnClear = document.getElementById('btn-batch-clear');
    const btnProcess = document.getElementById('btn-batch-process');
    const checkDocx = document.getElementById('batch-export-docx');
    const checkPdf = document.getElementById('batch-export-searchable-pdf');

    if (!modal || !btnOpen) return; // batch UI not present on this page

    let queue = [];
    let nextId = 1;
    let isProcessing = false;

    function getExt(filename) {
        const parts = filename.toLowerCase().split('.');
        return parts.length > 1 ? parts.pop() : '';
    }

    function getBaseName(filename) {
        const ext = getExt(filename);
        return ext ? filename.slice(0, -(ext.length + 1)) : filename;
    }

    function openModal() {
        modal.classList.remove('hidden');
    }

    function closeModal() {
        if (isProcessing) return;
        modal.classList.add('hidden');
    }

    function addFiles(fileList) {
        let added = 0;
        Array.from(fileList || []).forEach(file => {
            const ext = getExt(file.name);
            if (!ACCEPTED_EXT.has(ext)) return;
            queue.push({
                id: nextId++,
                file,
                name: file.name,
                baseName: getBaseName(file.name),
                ext,
                status: 'queued',
                message: ''
            });
            added++;
        });
        if (added > 0) renderList();
    }

    function statusBadge(item) {
        switch (item.status) {
            case 'queued': return '<i class="fa-regular fa-clock text-slate-400"></i>';
            case 'processing': return '<i class="fa-solid fa-spinner fa-spin text-[#0f4c81]"></i>';
            case 'done': return '<i class="fa-solid fa-circle-check text-emerald-600"></i>';
            case 'error': return '<i class="fa-solid fa-circle-exclamation text-rose-600"></i>';
            default: return '';
        }
    }

    function renderList() {
        if (queue.length === 0) {
            listEl.innerHTML = '<p class="text-slate-400 text-center py-6">No files queued yet.</p>';
        } else {
            listEl.innerHTML = queue.map(item => `
                <div class="flex items-center justify-between gap-2 py-2 px-1">
                    <div class="flex items-center gap-2 min-w-0">
                        ${statusBadge(item)}
                        <span class="truncate font-medium text-slate-700" title="${item.name}">${item.name}</span>
                    </div>
                    <div class="flex items-center gap-2 flex-shrink-0">
                        ${item.status === 'error' ? `<span class="text-rose-600 text-[11px]" title="${item.message}">Failed</span>` : ''}
                        ${!isProcessing ? `<button data-remove-id="${item.id}" class="text-slate-400 hover:text-rose-600 transition"><i class="fa-solid fa-xmark"></i></button>` : ''}
                    </div>
                </div>
            `).join('');

            listEl.querySelectorAll('[data-remove-id]').forEach(btn => {
                btn.addEventListener('click', () => {
                    const id = parseInt(btn.getAttribute('data-remove-id'), 10);
                    queue = queue.filter(q => q.id !== id);
                    renderList();
                });
            });
        }

        if (!isProcessing) {
            statusEl.textContent = `${queue.length} file${queue.length === 1 ? '' : 's'} queued`;
        }
    }

    function setProcessing(value) {
        isProcessing = value;
        btnProcess.disabled = value;
        btnClear.disabled = value;
        btnProcess.classList.toggle('opacity-50', value);
        btnProcess.classList.toggle('cursor-not-allowed', value);
    }

    function dedupeName(usedNames, name) {
        if (!usedNames.has(name)) {
            usedNames.add(name);
            return name;
        }
        const extIdx = name.lastIndexOf('.');
        const base = extIdx > -1 ? name.slice(0, extIdx) : name;
        const ext = extIdx > -1 ? name.slice(extIdx) : '';
        let counter = 2;
        let candidate = `${base} (${counter})${ext}`;
        while (usedNames.has(candidate)) {
            counter++;
            candidate = `${base} (${counter})${ext}`;
        }
        usedNames.add(candidate);
        return candidate;
    }

    async function convertOneFile(item, preset, rulesJson, exportDocx, exportPdf) {
        const formData = new FormData();
        formData.append('file', item.file);
        formData.append('preset', preset);
        formData.append('custom_rules_json', rulesJson);

        const res = await fetch('/api/convert', { method: 'POST', body: formData });
        const data = await res.json();
        if (!data.success) {
            throw new Error(data.detail || 'Conversion failed');
        }

        const convertedText = data.converted_text || data.original_text || '';
        const outputs = [];

        if (exportDocx) {
            const docxRes = await fetch('/api/export-docx', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    title: item.baseName,
                    text: convertedText,
                    font_name: 'Amiri',
                    font_size: 14
                })
            });
            if (docxRes.ok) {
                outputs.push({ name: `${item.baseName}.docx`, blob: await docxRes.blob() });
            }
        }

        if (exportPdf && item.ext === 'pdf') {
            const pdfFormData = new FormData();
            pdfFormData.append('file', item.file);
            pdfFormData.append('preset', preset);
            pdfFormData.append('custom_rules_json', rulesJson);
            const pdfRes = await fetch('/api/export-searchable-pdf', { method: 'POST', body: pdfFormData });
            if (pdfRes.ok) {
                outputs.push({ name: `${item.baseName}_searchable.pdf`, blob: await pdfRes.blob() });
            }
        }

        if (outputs.length === 0) {
            outputs.push({ name: `${item.baseName}.txt`, blob: new Blob([convertedText], { type: 'text/plain' }) });
        }

        return outputs;
    }

    async function runBatch() {
        if (queue.length === 0 || isProcessing) return;
        if (typeof JSZip === 'undefined') {
            alert('ZIP library failed to load. Check your internet connection and try again.');
            return;
        }

        const exportDocx = checkDocx ? checkDocx.checked : true;
        const exportPdf = checkPdf ? checkPdf.checked : true;
        const presetSelect = document.getElementById('preset-select');
        const preset = presetSelect ? presetSelect.value : 'alkanz_normal';
        const rulesJson = JSON.stringify(window.appRuleManager ? window.appRuleManager.getRules() : {});

        setProcessing(true);
        const zip = new JSZip();
        const usedNames = new Set();
        let successCount = 0;
        const errorLines = [];

        for (let i = 0; i < queue.length; i++) {
            const item = queue[i];
            item.status = 'processing';
            renderList();
            statusEl.textContent = `Processing ${i + 1}/${queue.length}: ${item.name}`;

            try {
                const outputs = await convertOneFile(item, preset, rulesJson, exportDocx, exportPdf);
                outputs.forEach(o => zip.file(dedupeName(usedNames, o.name), o.blob));
                item.status = 'done';
                successCount++;
            } catch (err) {
                console.error(`Batch conversion failed for ${item.name}:`, err);
                item.status = 'error';
                item.message = err.message || 'Unknown error';
                errorLines.push(`${item.name}: ${item.message}`);
            }
            renderList();
        }

        if (errorLines.length > 0) {
            zip.file('errors.txt', errorLines.join('\n'));
        }

        if (successCount === 0) {
            statusEl.textContent = 'All files failed to convert.';
            setProcessing(false);
            alert('All files failed to convert. See the list for details.');
            return;
        }

        statusEl.textContent = `Converted ${successCount}/${queue.length} files. Building ZIP...`;

        try {
            const zipBlob = await zip.generateAsync({ type: 'blob' });
            const url = URL.createObjectURL(zipBlob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `LSD_Batch_Export_${Date.now()}.zip`;
            document.body.appendChild(a);
            a.click();
            a.remove();
            URL.revokeObjectURL(url);
            statusEl.textContent = `Done! ${successCount}/${queue.length} files converted and downloaded.`;
        } catch (err) {
            console.error('ZIP build error:', err);
            statusEl.textContent = 'Failed to build the ZIP archive.';
            alert('Error building the ZIP archive: ' + err.message);
        } finally {
            setProcessing(false);
        }
    }

    btnOpen.addEventListener('click', openModal);
    if (btnClose) btnClose.addEventListener('click', closeModal);

    if (btnChooseFiles && fileInput) {
        btnChooseFiles.addEventListener('click', () => fileInput.click());
        fileInput.addEventListener('change', (e) => {
            addFiles(e.target.files);
            e.target.value = '';
        });
    }

    if (btnChooseFolder && folderInput) {
        btnChooseFolder.addEventListener('click', () => folderInput.click());
        folderInput.addEventListener('change', (e) => {
            addFiles(e.target.files);
            e.target.value = '';
        });
    }

    if (dropZone) {
        ['dragenter', 'dragover'].forEach(evt => {
            dropZone.addEventListener(evt, (e) => {
                e.preventDefault();
                e.stopPropagation();
                dropZone.classList.add('border-[#0f4c81]');
            });
        });
        ['dragleave', 'drop'].forEach(evt => {
            dropZone.addEventListener(evt, (e) => {
                e.preventDefault();
                e.stopPropagation();
                dropZone.classList.remove('border-[#0f4c81]');
            });
        });
        dropZone.addEventListener('drop', (e) => {
            const dt = e.dataTransfer;
            if (dt && dt.files && dt.files.length > 0) addFiles(dt.files);
        });
    }

    if (btnClear) {
        btnClear.addEventListener('click', () => {
            if (isProcessing) return;
            queue = [];
            renderList();
        });
    }

    if (btnProcess) {
        btnProcess.addEventListener('click', runBatch);
    }

    renderList();
});
