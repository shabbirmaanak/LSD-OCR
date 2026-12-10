/**
 * Double-Tap Letter Fix - standalone tool.
 * Converts legacy doubled-letter typing (سس, كك, ثث, جج, ضض, صص...) into the
 * correct single Lisan al-Dawat Unicode character, using the server's
 * "doubletap" preset rules (see backend/converter_engine.py).
 */

function showToast(message, type) {
    const container = document.getElementById('toast-container');
    if (!container) return;
    const colors = { success: 'bg-emerald-700', error: 'bg-rose-700', info: 'bg-[#1d4d90]' };
    const toast = document.createElement('div');
    toast.className = `${colors[type] || colors.info} text-white text-xs font-semibold px-4 py-2.5 rounded-xl shadow-lg pointer-events-auto animate-in fade-in slide-in-from-bottom-2 duration-200`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => {
        toast.classList.add('opacity-0', 'transition-opacity', 'duration-300');
        setTimeout(() => toast.remove(), 300);
    }, 2800);
}

async function safeJson(response) {
    const contentType = response.headers.get('content-type') || '';
    if (!contentType.includes('application/json')) {
        let detail;
        if (response.status === 504 || response.status === 408) {
            detail = "The server took too long to respond. Try a smaller file, or try again in a moment.";
        } else if (response.status === 413) {
            detail = "That file is too large for the server to accept. Try a smaller file.";
        } else if (!response.ok) {
            detail = `The server returned an unexpected error (status ${response.status}). Please try again in a moment.`;
        } else {
            detail = "The server sent back a response that couldn't be read. Please try again.";
        }
        return { success: false, detail };
    }
    try {
        return await response.json();
    } catch (e) {
        return { success: false, detail: "The server's response could not be understood. Please try again." };
    }
}

document.addEventListener('DOMContentLoaded', () => {
    const inputEl = document.getElementById('dt-input');
    const outputEl = document.getElementById('dt-output');
    const statusEl = document.getElementById('dt-status');
    const fileInput = document.getElementById('dt-file-input');
    const fontSelect = document.getElementById('dt-font-select');

    let lastConverted = '';

    function applyOutputFont(fontName) {
        outputEl.style.fontFamily = `'${fontName}', 'Amiri', serif`;
    }

    if (fontSelect) {
        applyOutputFont(fontSelect.value);
        fontSelect.addEventListener('change', () => applyOutputFont(fontSelect.value));
    }

    function setStatus(text) {
        if (!text) {
            statusEl.classList.add('hidden');
            statusEl.textContent = '';
            return;
        }
        statusEl.textContent = text;
        statusEl.classList.remove('hidden');
    }

    async function convertText(text) {
        const form = new FormData();
        form.append('text', text);
        form.append('preset', 'doubletap');

        const res = await fetch('/api/convert', { method: 'POST', body: form });
        const data = await safeJson(res);
        if (!data.success) {
            showToast(data.detail || 'Conversion failed.', 'error');
            return;
        }
        lastConverted = data.converted_text || '';
        outputEl.textContent = lastConverted;
        setStatus(data.replacements_count > 0
            ? `${data.replacements_count} letter${data.replacements_count === 1 ? '' : 's'} fixed.`
            : 'No double-tapped letters found - text already looks fine.');
    }

    document.getElementById('dt-btn-convert').addEventListener('click', () => {
        const text = inputEl.value;
        if (!text.trim()) {
            showToast('Paste some text first.', 'error');
            return;
        }
        convertText(text);
    });

    document.getElementById('dt-btn-clear').addEventListener('click', () => {
        inputEl.value = '';
        outputEl.textContent = '';
        lastConverted = '';
        setStatus('');
    });

    document.getElementById('dt-btn-copy').addEventListener('click', async () => {
        if (!lastConverted) {
            showToast('Nothing to copy yet.', 'error');
            return;
        }
        try {
            await navigator.clipboard.writeText(lastConverted);
            showToast('Copied to clipboard.', 'success');
        } catch (e) {
            showToast('Could not copy - select and copy manually.', 'error');
        }
    });

    document.getElementById('dt-btn-download').addEventListener('click', async () => {
        if (!lastConverted) {
            showToast('Convert some text first.', 'error');
            return;
        }
        try {
            const res = await fetch('/api/export-docx', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ title: 'Lisan al Dawat Document', text: lastConverted })
            });
            if (!res.ok) {
                showToast('Could not generate the Word file.', 'error');
                return;
            }
            const blob = await res.blob();
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = 'LSD_Converted_Document.docx';
            document.body.appendChild(a);
            a.click();
            a.remove();
            URL.revokeObjectURL(url);
        } catch (e) {
            showToast('Could not generate the Word file.', 'error');
        }
    });

    fileInput.addEventListener('change', async () => {
        const file = fileInput.files[0];
        if (!file) return;
        setStatus('Reading file...');
        try {
            const form = new FormData();
            form.append('file', file);
            form.append('preset', 'doubletap');
            const res = await fetch('/api/convert', { method: 'POST', body: form });
            const data = await safeJson(res);
            if (!data.success) {
                showToast(data.detail || 'Could not read that file.', 'error');
                setStatus('');
                return;
            }
            inputEl.value = data.original_text || '';
            lastConverted = data.converted_text || '';
            outputEl.textContent = lastConverted;
            setStatus(data.replacements_count > 0
                ? `${data.replacements_count} letter${data.replacements_count === 1 ? '' : 's'} fixed.`
                : 'No double-tapped letters found - text already looks fine.');
            showToast('File converted.', 'success');
        } catch (e) {
            showToast('Could not read that file.', 'error');
            setStatus('');
        } finally {
            fileInput.value = '';
        }
    });
});
