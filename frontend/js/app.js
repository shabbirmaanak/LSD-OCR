/**
 * Main Application Controller for Non-AI Alkanz Unicode Document Converter
 * 100% Deterministic Document Converter for .docx, .txt, and .pdf
 */

window.showToast = function (message, type) {
    const container = document.getElementById('toast-container');
    if (!container) return;
    const colors = {
        success: 'bg-emerald-700',
        error: 'bg-rose-700',
        info: 'bg-[#1d4d90]'
    };
    const toast = document.createElement('div');
    toast.className = `${colors[type] || colors.info} text-white text-xs font-semibold px-4 py-2.5 rounded-xl shadow-lg pointer-events-auto animate-in fade-in slide-in-from-bottom-2 duration-200`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => {
        toast.classList.add('opacity-0', 'transition-opacity', 'duration-300');
        setTimeout(() => toast.remove(), 300);
    }, 2800);
};

/**
 * Parses a fetch Response as JSON without ever throwing a raw
 * "Unexpected token" SyntaxError when the server - or the hosting
 * platform in front of it - returns something that isn't JSON at all
 * (e.g. Vercel's own timeout/error page after killing a slow request,
 * or a size-limit rejection). Every caller already branches on
 * data.success/data.detail, so returning that same shape here keeps
 * all of that existing handling working unchanged, instead of each
 * call site needing its own try/catch around a parse failure.
 */
async function safeJson(response) {
    const contentType = response.headers.get('content-type') || '';
    if (!contentType.includes('application/json')) {
        let detail;
        if (response.status === 504 || response.status === 408) {
            detail = "The server took too long to respond - it may be processing a large or complex file. Try a smaller file, or try again in a moment.";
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
    const ruleManager = new RuleManager('rules-grid', 'preset-select');
    const editor = new TextEditor('input-editor', 'output-editor', 'font-select', 'replacement-stats');
    const PUNCTUATION_SET = new Set(['،', '؛', '.', ':', '!', '؟', '"', '(', ')', '[', ']', '•']);
    let lastLayoutBlocks = null;
    let lastUploadedImage = null; // { file, base64 } when the last upload was a photo/scan

    // Every path that fills the canvas (upload, sample text, paste, fix-spaced,
    // reverse word/line order) goes through editor.setOutputText, so wrapping
    // it once here is enough to keep the empty-state hint in sync everywhere.
    const _setOutputText = editor.setOutputText.bind(editor);
    editor.setOutputText = function (val) {
        _setOutputText(val);
        updateCanvasEmptyHint();
        checkSpelling(val);
    };

    // Lisanly spell check: the same dictionary/engine the Lisanly browser
    // extension and keyboard use, already live at /api/lisanly/check.
    // Swallows its own errors - a spelling review is a bonus on top of the
    // conversion, never something that should block or alarm over it if
    // the dictionary service is briefly unavailable.
    let spellCheckSeq = 0;
    async function checkSpelling(text) {
        const mySeq = ++spellCheckSeq;
        if (!text || !text.trim()) { editor.setSpellIssues([]); return; }
        const MAX_CHARS = 20000;
        const capped = text.length > MAX_CHARS ? text.slice(0, MAX_CHARS) : text;
        try {
            const response = await fetch('/api/lisanly/check', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ text: capped, ignored: Array.from(editor.ignoredSpellWords || []) })
            });
            if (mySeq !== spellCheckSeq) return; // a newer check superseded this one
            const data = await safeJson(response);
            editor.setSpellIssues((data && Array.isArray(data.issues)) ? data.issues : []);
        } catch (err) {
            console.warn('Lisanly spell check unavailable:', err);
            if (mySeq === spellCheckSeq) editor.setSpellIssues([]);
        }
    }

    function updateCanvasEmptyHint() {
        const hint = document.getElementById('canvas-empty-hint');
        const outputEditor = document.getElementById('output-editor');
        if (hint && outputEditor) {
            hint.classList.toggle('hidden', outputEditor.value.trim().length > 0);
        }
    }

    function setLayoutBlocks(blocks) {
        lastLayoutBlocks = (blocks && blocks.length > 0) ? blocks : null;
        const btnLayout = document.getElementById('btn-export-docx-layout');
        if (btnLayout) {
            if (lastLayoutBlocks) {
                btnLayout.classList.remove('hidden');
            } else {
                btnLayout.classList.add('hidden');
            }
        }
    }

    function setUploadedImage(file, base64) {
        lastUploadedImage = (file && base64) ? { file, base64 } : null;
        const banner = document.getElementById('handwriting-banner');
        if (banner) {
            banner.classList.toggle('hidden', !lastUploadedImage);
        }
    }

    // Register rule change callback
    window.onRuleChanged = () => {
        performLiveConversion();
    };

    loadCustomFonts();
    setupInputEvents();
    setupFontUpload();
    setupActions();
    setupSuggestFix();
    setupHandwritingModal();
    setupCollapsiblePanels();
    loadCommunityRules();
    updateCanvasEmptyHint();

    function setupCollapsiblePanels() {
        const btnToggleRules = document.getElementById('btn-toggle-rules');
        const rulesPanel = document.getElementById('rules-editor-panel');
        if (btnToggleRules && rulesPanel) {
            btnToggleRules.addEventListener('click', () => {
                rulesPanel.classList.toggle('hidden');
            });
        }

        const btnToggleMoreTools = document.getElementById('btn-toggle-more-tools');
        const moreToolsPanel = document.getElementById('more-tools-panel');
        if (btnToggleMoreTools && moreToolsPanel) {
            btnToggleMoreTools.addEventListener('click', (e) => {
                e.stopPropagation();
                moreToolsPanel.classList.toggle('hidden');
            });
            // It's a floating dropdown now, not an inline panel - close it on an
            // outside click, or after picking one of its own actions.
            moreToolsPanel.addEventListener('click', (e) => {
                if (e.target.closest('button')) {
                    moreToolsPanel.classList.add('hidden');
                }
            });
            document.addEventListener('click', (e) => {
                if (!moreToolsPanel.classList.contains('hidden') && !moreToolsPanel.contains(e.target) && e.target !== btnToggleMoreTools) {
                    moreToolsPanel.classList.add('hidden');
                    if (moreToolsChevron) moreToolsChevron.classList.remove('rotate-180');
                }
            });
        }
    }

    const presetSelectEl = document.getElementById('preset-select');
    if (presetSelectEl) {
        presetSelectEl.addEventListener('change', () => loadCommunityRules());
    }

    async function loadCommunityRules() {
        try {
            const presetSelect = document.getElementById('preset-select');
            const preset = presetSelect ? presetSelect.value : 'alkanz_normal';
            const res = await fetch(`/api/rules/community?preset=${encodeURIComponent(preset)}`);
            const data = await safeJson(res);
            if (data.success && data.rules && Object.keys(data.rules).length > 0) {
                Object.assign(ruleManager.rules, data.rules);
                ruleManager.render();
                performLiveConversion();
            }
        } catch (e) {
            console.error("Error loading community rules:", e);
        }
    }

    function setupSuggestFix() {
        const btnOpen = document.getElementById('btn-suggest-fix');
        const btnClose = document.getElementById('btn-close-suggest-modal');
        const btnCancel = document.getElementById('btn-cancel-suggest');
        const btnSubmit = document.getElementById('btn-submit-suggest');
        const modal = document.getElementById('suggest-fix-modal');
        const originalField = document.getElementById('suggest-original');
        const correctedField = document.getElementById('suggest-corrected');
        const contextField = document.getElementById('suggest-context');
        const statusMsg = document.getElementById('suggest-status-msg');

        if (!modal || !btnOpen) return;

        function openModal(prefillWord) {
            const outputEditor = document.getElementById('output-editor');
            const selected = outputEditor ? outputEditor.value.substring(outputEditor.selectionStart, outputEditor.selectionEnd) : '';
            originalField.value = prefillWord || selected || '';
            correctedField.value = '';
            contextField.value = '';
            statusMsg.classList.add('hidden');
            modal.classList.remove('hidden');
            if (prefillWord) correctedField.focus();
        }

        function closeModal() {
            modal.classList.add('hidden');
        }

        btnOpen.addEventListener('click', () => openModal());
        if (btnClose) btnClose.addEventListener('click', closeModal);
        if (btnCancel) btnCancel.addEventListener('click', closeModal);

        // The spell-check popover's "Suggest a fix" button (no dictionary
        // suggestion to offer, e.g. a name it doesn't know) opens this same
        // modal, pre-filled with the flagged word.
        document.addEventListener('lisanly:suggest-fix', (e) => openModal(e.detail && e.detail.word));

        if (btnSubmit) {
            btnSubmit.addEventListener('click', async () => {
                const original = originalField.value.trim();
                const corrected = correctedField.value.trim();
                const context = contextField.value.trim();

                if (!original || !corrected) {
                    statusMsg.textContent = "Please fill in both the wrong text and the corrected text.";
                    statusMsg.className = "text-xs text-rose-600";
                    statusMsg.classList.remove('hidden');
                    return;
                }

                const presetSelect = document.getElementById('preset-select');
                const preset = presetSelect ? presetSelect.value : 'alkanz_normal';

                btnSubmit.disabled = true;
                btnSubmit.textContent = "Submitting...";

                try {
                    const res = await fetch('/api/suggestions', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            original_snippet: original,
                            corrected_snippet: corrected,
                            context: context,
                            preset: preset
                        })
                    });
                    const data = await safeJson(res);
                    if (data.success) {
                        statusMsg.textContent = "Thanks! Your suggestion was submitted for review.";
                        statusMsg.className = "text-xs text-emerald-700";
                        statusMsg.classList.remove('hidden');
                        setTimeout(() => {
                            closeModal();
                            if (window.showToast) window.showToast("Suggestion submitted for review — thank you!", "success");
                        }, 1200);
                    } else {
                        statusMsg.textContent = "Error: " + (data.detail || "Could not submit suggestion.");
                        statusMsg.className = "text-xs text-rose-600";
                        statusMsg.classList.remove('hidden');
                    }
                } catch (err) {
                    statusMsg.textContent = "Network error: " + err.message;
                    statusMsg.className = "text-xs text-rose-600";
                    statusMsg.classList.remove('hidden');
                } finally {
                    btnSubmit.disabled = false;
                    btnSubmit.textContent = "Submit Suggestion";
                }
            });
        }
    }

    function setupHandwritingModal() {
        const btnOpen = document.getElementById('btn-handwriting-help');
        const btnClose = document.getElementById('btn-close-handwriting-modal');
        const btnCancel = document.getElementById('btn-cancel-handwriting');
        const btnSubmit = document.getElementById('btn-submit-handwriting');
        const modal = document.getElementById('handwriting-modal');
        const previewImg = document.getElementById('handwriting-modal-preview');
        const transcriptionField = document.getElementById('handwriting-transcription');
        const contextField = document.getElementById('handwriting-context');
        const statusMsg = document.getElementById('handwriting-status-msg');

        if (!modal || !btnOpen) return;

        function openModal() {
            if (!lastUploadedImage) return;
            previewImg.src = lastUploadedImage.base64;
            const outputEditor = document.getElementById('output-editor');
            transcriptionField.value = outputEditor ? outputEditor.value : '';
            contextField.value = '';
            statusMsg.classList.add('hidden');
            modal.classList.remove('hidden');
        }

        function closeModal() {
            modal.classList.add('hidden');
        }

        btnOpen.addEventListener('click', openModal);
        if (btnClose) btnClose.addEventListener('click', closeModal);
        if (btnCancel) btnCancel.addEventListener('click', closeModal);

        if (btnSubmit) {
            btnSubmit.addEventListener('click', async () => {
                const transcription = transcriptionField.value.trim();
                const context = contextField.value.trim();

                if (!transcription) {
                    statusMsg.textContent = "Please type the correct transcription of the handwriting.";
                    statusMsg.className = "text-xs text-rose-600";
                    statusMsg.classList.remove('hidden');
                    return;
                }
                if (!lastUploadedImage) {
                    statusMsg.textContent = "No uploaded image found. Please upload a photo first.";
                    statusMsg.className = "text-xs text-rose-600";
                    statusMsg.classList.remove('hidden');
                    return;
                }

                btnSubmit.disabled = true;
                btnSubmit.textContent = "Submitting...";

                try {
                    const formData = new FormData();
                    formData.append('file', lastUploadedImage.file);
                    formData.append('transcription', transcription);
                    formData.append('context', context);

                    const res = await fetch('/api/handwriting-samples', {
                        method: 'POST',
                        body: formData
                    });
                    const data = await safeJson(res);
                    if (data.success) {
                        statusMsg.textContent = "Thanks! Your sample was submitted for review.";
                        statusMsg.className = "text-xs text-emerald-700";
                        statusMsg.classList.remove('hidden');
                        setTimeout(() => {
                            closeModal();
                            if (window.showToast) window.showToast("Handwriting sample submitted — thank you for helping train it!", "success");
                        }, 1200);
                    } else {
                        statusMsg.textContent = "Error: " + (data.detail || "Could not submit sample.");
                        statusMsg.className = "text-xs text-rose-600";
                        statusMsg.classList.remove('hidden');
                    }
                } catch (err) {
                    statusMsg.textContent = "Network error: " + err.message;
                    statusMsg.className = "text-xs text-rose-600";
                    statusMsg.classList.remove('hidden');
                } finally {
                    btnSubmit.disabled = false;
                    btnSubmit.textContent = "Submit Sample";
                }
            });
        }
    }

    function setupFontUpload() {
        const btnUploadFont = document.getElementById('btn-upload-font');
        const fontFileInput = document.getElementById('font-file-input');

        if (btnUploadFont && fontFileInput) {
            btnUploadFont.addEventListener('click', () => fontFileInput.click());
            fontFileInput.addEventListener('change', async (e) => {
                if (e.target.files && e.target.files.length > 0) {
                    await uploadFontFile(e.target.files[0]);
                    e.target.value = '';
                }
            });
        }
    }

    async function uploadFontFile(file) {
        updateStatus(`Uploading custom font ${file.name}...`, true);
        try {
            const formData = new FormData();
            formData.append('file', file);

            const res = await fetch('/api/upload-font', {
                method: 'POST',
                body: formData
            });

            const data = await safeJson(res);
            if (data.success) {
                injectFontFace(data.font_name, data.url);
                addFontOption(data.font_name, true);
                updateStatus(`Font ${data.font_name} added successfully!`, false);
            } else {
                alert("Error uploading font: " + (data.detail || "Unknown error"));
            }
        } catch (err) {
            console.error("Font upload error:", err);
            alert("Font upload failed: " + err.message);
        } finally {
            updateStatus("Ready for instant conversion", false);
        }
    }

    async function loadCustomFonts() {
        try {
            const res = await fetch('/api/fonts');
            const data = await safeJson(res);
            if (data.success && data.fonts) {
                const optGroup = document.getElementById('optgroup-custom-fonts');
                if (optGroup) optGroup.innerHTML = '';
                data.fonts.forEach(f => {
                    injectFontFace(f.font_name, f.url);
                    addFontOption(f.font_name, false);
                });
            }
        } catch (e) {
            console.error("Error loading fonts:", e);
        }
    }

    function injectFontFace(fontName, fontUrl) {
        const styleId = `font-face-${fontName.replace(/\s+/g, '-')}`;
        if (document.getElementById(styleId)) return;
        const style = document.createElement('style');
        style.id = styleId;
        style.appendChild(document.createTextNode(`
            @font-face {
                font-family: '${fontName}';
                src: url('${fontUrl}');
                font-weight: normal;
                font-style: normal;
            }
        `));
        document.head.appendChild(style);
    }

    function addFontOption(fontName, selectIt) {
        const optGroup = document.getElementById('optgroup-custom-fonts');
        const fontSelect = document.getElementById('font-select');
        if (!optGroup || !fontSelect) return;

        let opt = Array.from(fontSelect.options).find(o => o.value === fontName);
        if (!opt) {
            opt = document.createElement('option');
            opt.value = fontName;
            opt.textContent = fontName;
            optGroup.appendChild(opt);
        }

        if (selectIt) {
            fontSelect.value = fontName;
            editor.setFont(fontName);
        }
    }

    function setupInputEvents() {
        const outputEditor = document.getElementById('output-editor');
        if (outputEditor) {
            outputEditor.addEventListener('input', () => {
                performLiveConversion();
                updateCanvasEmptyHint();
            });
        }

        const btnUploadTop = document.getElementById('btn-upload-top');
        const fileInput = document.getElementById('file-input');
        if (btnUploadTop && fileInput) {
            btnUploadTop.addEventListener('click', () => fileInput.click());
        }
        if (fileInput) {
            fileInput.addEventListener('change', (e) => {
                if (e.target.files && e.target.files.length > 0) {
                    uploadAndConvertFile(e.target.files[0]);
                    e.target.value = '';
                }
            });
        }

        const emptyHint = document.getElementById('canvas-empty-hint-trigger');
        if (emptyHint && fileInput) {
            emptyHint.addEventListener('click', () => fileInput.click());
            emptyHint.addEventListener('keydown', (e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    fileInput.click();
                }
            });
        }

        const btnPasteInput = document.getElementById('btn-paste-input');
        if (btnPasteInput) {
            btnPasteInput.addEventListener('click', async () => {
                try {
                    const clipboardText = await navigator.clipboard.readText();
                    if (clipboardText) {
                        editor.setOutputText(clipboardText);
                        setLayoutBlocks(null);
                        setUploadedImage(null, null);
                        performLiveConversion();
                        updateStatus("Text pasted from clipboard successfully!", false);
                    } else {
                        alert("Clipboard is empty! No text found.");
                    }
                } catch (err) {
                    console.error("Clipboard paste error:", err);
                    alert("You can use Ctrl+V or Cmd+V to paste text directly into the text editor.");
                }
            });
        }

        // Hand-off from the Phonetic Typing page's "Open in Converter" link:
        // it already produced real Lisanul Dawat script (not raw English), so
        // this is the same path as a clipboard paste, not a from-scratch
        // conversion. Read-then-remove so a later plain visit to /converter
        // never picks up stale text from an old tab.
        const handoffText = sessionStorage.getItem('lsd_handoff_text');
        if (handoffText) {
            sessionStorage.removeItem('lsd_handoff_text');
            editor.setOutputText(handoffText);
            setLayoutBlocks(null);
            setUploadedImage(null, null);
            performLiveConversion();
            updateStatus("Loaded from Phonetic Typing - ready to check spelling, fix up, or export.", false);
        }

        const btnFixSpaced = document.getElementById('btn-fix-spaced');
        if (btnFixSpaced) {
            btnFixSpaced.addEventListener('click', () => {
                const currentText = editor.getOutputText();
                if (!currentText) return;
                const lines = currentText.split('\n');
                const fixed = lines.map(line => rejoinSpacedArabicLetters(line));
                editor.setOutputText(fixed.join('\n'));
                updateStatus("Disconnected letter spaces rejoined successfully!", false);
            });
        }

        const btnCheckSpelling = document.getElementById('btn-check-spelling');
        if (btnCheckSpelling) {
            btnCheckSpelling.addEventListener('click', async () => {
                const currentText = editor.getOutputText();
                if (!currentText) return;
                updateStatus("Checking spelling against the Lisanly dictionary...", false);
                await checkSpelling(currentText);
                updateStatus("Ready for instant conversion", false);
                if (editor.spellIssues.length) editor.showSpellingView(true);
                else if (window.showToast) window.showToast("No spelling issues found.", "success");
            });
        }

        const btnReverseFlow = document.getElementById('btn-reverse-flow');
        if (btnReverseFlow) {
            btnReverseFlow.addEventListener('click', () => {
                const currentText = editor.getOutputText();
                if (!currentText) return;
                const lines = currentText.split('\n');
                const flipped = lines.map(line => fixWordReversedLine(line));
                editor.setOutputText(flipped.join('\n'));
                updateStatus("Word flow flipped per line successfully!", false);
            });
        }

        const btnReverseLines = document.getElementById('btn-reverse-lines');
        if (btnReverseLines) {
            btnReverseLines.addEventListener('click', () => {
                const currentText = editor.getOutputText();
                if (!currentText) return;
                const lines = currentText.split('\n');
                lines.reverse();
                editor.setOutputText(lines.join('\n'));
                updateStatus("Vertical line order reversed (top-to-bottom)!", false);
            });
        }

        // Drag and drop events
        const dropZone = document.getElementById('input-drop-zone');
        const dropOverlay = document.getElementById('drop-overlay');

        if (dropZone) {
            ['dragenter', 'dragover'].forEach(eventName => {
                dropZone.addEventListener(eventName, (e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    if (dropOverlay) dropOverlay.classList.remove('hidden');
                }, false);
            });

            ['dragleave', 'drop'].forEach(eventName => {
                dropZone.addEventListener(eventName, (e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    if (dropOverlay) dropOverlay.classList.add('hidden');
                }, false);
            });

            dropZone.addEventListener('drop', (e) => {
                const dt = e.dataTransfer;
                const files = dt ? dt.files : null;
                if (files && files.length > 0) {
                    uploadAndConvertFile(files[0]);
                }
            }, false);
        }
    }

    function sanitizeText(text) {
        if (!text) return "";
        const clean = text.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
        return clean.replace(/[\u200e\u200f\ufeff\u202a-\u202e\xa0]/g, '');
    }

    function rejoinSpacedArabicLetters(line) {
        const cleanLine = line.replace(/ـ/g, '').replace(/\u200c/g, '').replace(/\u200d/g, '');
        if (!cleanLine.trim()) return "";
        const tokens = cleanLine.trim().split(/\s+/);
        const merged = [];
        let buffer = "";

        for (let tok of tokens) {
            const cleanT = tok.replace(/[^\w]/g, '');
            const hasArabic = /[\u0600-\u06ff]/.test(cleanT);
            const isSingleLetter = hasArabic && cleanT.length <= 1;

            if (isSingleLetter) {
                buffer += tok;
            } else {
                if (buffer) {
                    merged.push(buffer);
                    buffer = "";
                }
                merged.push(tok);
            }
        }
        if (buffer) merged.push(buffer);
        return merged.join(' ');
    }

    function fixWordReversedLine(line) {
        if (!line || !line.trim()) return "";
        const tokens = line.trim().split(/\s+/);
        if (tokens.length <= 1) return line.trim();

        tokens.reverse();

        const cleaned = tokens.map(tok => {
            let leading = "";
            let core = tok;
            while (core.length > 1 && PUNCTUATION_SET.has(core[0])) {
                leading += core[0];
                core = core.slice(1);
            }
            return core + leading;
        });

        let res = cleaned.join(' ');
        res = res.replace(/\s+([،؛.:!?])/g, '$1');
        return res.replace(/\s+/g, ' ').trim();
    }

    function performLiveConversion() {
        const rawText = editor.getOutputText();
        if (!rawText) {
            editor.setStats(0);
            return;
        }

        const rules = ruleManager.getRules();
        let converted = sanitizeText(rawText);
        let count = 0;

        const sortedKeys = Object.keys(rules).sort((a, b) => b.length - a.length);

        for (let src of sortedKeys) {
            if (!src) continue;
            const tgt = rules[src];
            const occurrences = (converted.split(src).length - 1);
            if (occurrences > 0) {
                converted = converted.split(src).join(tgt);
                count += occurrences;
            }
        }

        editor.setOutputText(converted);
        editor.setStats(count);
    }

    function showPreloader(titleText, subText) {
        const preloader = document.getElementById('upload-preloader');
        const titleEl = document.getElementById('preloader-title');
        const subEl = document.getElementById('preloader-subtext');
        const percentEl = document.getElementById('preloader-percent-text');
        const circlePath = document.getElementById('preloader-progress-circle');

        if (!preloader) return;
        if (titleText && titleEl) titleEl.textContent = titleText;
        if (subText && subEl) subEl.textContent = subText;

        if (percentEl) percentEl.textContent = '0%';
        if (circlePath) circlePath.setAttribute('stroke-dasharray', '0, 100');

        preloader.classList.remove('hidden');

        let currentPct = 0;
        if (window.preloaderInterval) clearInterval(window.preloaderInterval);
        
        window.preloaderInterval = setInterval(() => {
            if (currentPct < 90) {
                currentPct += Math.floor(Math.random() * 15) + 10;
                if (currentPct > 90) currentPct = 90;
                if (percentEl) percentEl.textContent = `${currentPct}%`;
                if (circlePath) circlePath.setAttribute('stroke-dasharray', `${currentPct}, 100`);
            }
        }, 150);
    }

    function setPreloaderPercent(pct) {
        const percentEl = document.getElementById('preloader-percent-text');
        const circlePath = document.getElementById('preloader-progress-circle');
        if (window.preloaderInterval) clearInterval(window.preloaderInterval);
        const clamped = Math.max(0, Math.min(100, pct));
        if (percentEl) percentEl.textContent = `${clamped}%`;
        if (circlePath) circlePath.setAttribute('stroke-dasharray', `${clamped}, 100`);
    }

    function hidePreloader() {
        const preloader = document.getElementById('upload-preloader');
        const percentEl = document.getElementById('preloader-percent-text');
        const circlePath = document.getElementById('preloader-progress-circle');

        if (window.preloaderInterval) clearInterval(window.preloaderInterval);

        if (percentEl) percentEl.textContent = '100%';
        if (circlePath) circlePath.setAttribute('stroke-dasharray', '100, 100');

        setTimeout(() => {
            if (preloader) preloader.classList.add('hidden');
        }, 250);
    }

    // Vercel's serverless functions hard-cap incoming request bodies at
    // roughly 4.5MB (a platform limit, not something our own backend can
    // raise) - this is what produced the "is not valid JSON" 413 error
    // some users hit. Files above this go straight to Vercel Blob from the
    // browser instead, bypassing that limit entirely; /api/convert then
    // just fetches the bytes by URL. Kept comfortably under 4.5MB to leave
    // room for multipart/form overhead.
    const BLOB_UPLOAD_THRESHOLD_BYTES = 4 * 1024 * 1024;

    // A browser's own File.type sniffing is unreliable for exactly the
    // formats this tool accepts - confirmed report: a large upload failing
    // specifically on the Vercel Blob path (small files go straight through
    // /api/convert's multipart body instead, which only ever looks at the
    // filename extension and never hits this). Blob's upload token enforces
    // an allowlist of content types; some mobile browsers/file pickers
    // report "" or "application/octet-stream" for a perfectly normal PDF or
    // .docx, which that allowlist then rejects. Deriving the content type
    // from the filename extension ourselves - the same source of truth the
    // backend already uses - removes the dependency on that sniffing
    // entirely instead of trying to allowlist every misreported value.
    const EXTENSION_MIME_TYPES = {
        pdf: 'application/pdf',
        docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        txt: 'text/plain',
        png: 'image/png',
        jpg: 'image/jpeg',
        jpeg: 'image/jpeg',
        webp: 'image/webp',
        bmp: 'image/bmp',
        tif: 'image/tiff',
        tiff: 'image/tiff',
    };

    function mimeTypeForFilename(filename) {
        const ext = (filename.split('.').pop() || '').toLowerCase();
        return EXTENSION_MIME_TYPES[ext] || 'application/octet-stream';
    }

    // Raw bytes per request to api/chunked-upload - comfortably under
    // Vercel's ~4.5MB function body cap (no base64 inflation: sent as
    // application/octet-stream, not JSON), and small enough that no single
    // request needs a long-lived connection even on a weak link.
    const UPLOAD_CHUNK_SIZE_BYTES = 3 * 1024 * 1024;
    const UPLOAD_CHUNK_CONCURRENCY = 3;
    const UPLOAD_CHUNK_TIMEOUT_MS = 30000;
    const UPLOAD_CHUNK_MAX_ATTEMPTS = 3;

    function newUploadSessionId() {
        if (window.crypto && typeof window.crypto.randomUUID === 'function') {
            return window.crypto.randomUUID();
        }
        return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    }

    async function postChunkedUpload(action, { headers = {}, body } = {}) {
        const response = await fetch('/api/chunked-upload', {
            method: 'POST',
            headers: { 'X-Action': action, ...headers },
            body,
        });
        const data = await safeJson(response);
        if (!response.ok) {
            throw new Error(data.error || `Request failed (HTTP ${response.status})`);
        }
        return data;
    }

    async function uploadOneChunkWithRetry(sessionId, index, chunkBlob) {
        let lastErr;
        for (let attempt = 1; attempt <= UPLOAD_CHUNK_MAX_ATTEMPTS; attempt++) {
            const controller = new AbortController();
            const timer = setTimeout(() => controller.abort(), UPLOAD_CHUNK_TIMEOUT_MS);
            try {
                await postChunkedUpload('chunk', {
                    headers: {
                        'Content-Type': 'application/octet-stream',
                        'X-Session-Id': sessionId,
                        'X-Chunk-Index': String(index),
                    },
                    body: chunkBlob,
                });
                clearTimeout(timer);
                return;
            } catch (err) {
                clearTimeout(timer);
                lastErr = controller.signal.aborted
                    ? new Error(`timed out after ${UPLOAD_CHUNK_TIMEOUT_MS / 1000}s`)
                    : err;
                if (attempt < UPLOAD_CHUNK_MAX_ATTEMPTS) {
                    await new Promise((resolve) => setTimeout(resolve, 1000 * attempt));
                }
            }
        }
        throw new Error(`Part ${index + 1} failed after ${UPLOAD_CHUNK_MAX_ATTEMPTS} attempts (${lastErr && lastErr.message ? lastErr.message : lastErr}). Please try uploading again.`);
    }

    // Splits `file` into small pieces, uploads them to our own domain with
    // limited concurrency and per-piece retries, then asks the server to
    // reassemble them. Returns {url, filename} - the same shape /api/convert
    // already expects for a blob-backed upload.
    async function uploadFileInChunks(file, onProgress) {
        const sessionId = newUploadSessionId();
        const totalChunks = Math.max(1, Math.ceil(file.size / UPLOAD_CHUNK_SIZE_BYTES));
        const indexQueue = Array.from({ length: totalChunks }, (_, i) => i);
        let completedChunks = 0;

        const worker = async () => {
            while (indexQueue.length > 0) {
                const index = indexQueue.shift();
                const start = index * UPLOAD_CHUNK_SIZE_BYTES;
                const end = Math.min(start + UPLOAD_CHUNK_SIZE_BYTES, file.size);
                await uploadOneChunkWithRetry(sessionId, index, file.slice(start, end));
                completedChunks += 1;
                if (onProgress) onProgress(Math.round((completedChunks / totalChunks) * 100));
            }
        };
        await Promise.all(Array.from({ length: Math.min(UPLOAD_CHUNK_CONCURRENCY, totalChunks) }, worker));

        let lastErr;
        for (let attempt = 1; attempt <= 2; attempt++) {
            try {
                return await postChunkedUpload('finalize', {
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        sessionId,
                        chunkCount: totalChunks,
                        filename: file.name,
                        contentType: mimeTypeForFilename(file.name),
                    }),
                });
            } catch (err) {
                lastErr = err;
                if (attempt < 2) await new Promise((resolve) => setTimeout(resolve, 1500));
            }
        }
        throw new Error(`Could not finish assembling the upload: ${lastErr && lastErr.message ? lastErr.message : lastErr}`);
    }

    async function uploadAndConvertFile(file) {
        const isLargeFile = file.size > BLOB_UPLOAD_THRESHOLD_BYTES;
        updateStatus(`Uploading & extracting ${file.name}...`, true);
        showPreloader("Extracting & Converting Document...", "Applying Lisan al-Dawat rules and preserving original layout");

        // The server now rejects an image upload as a conversion result (OCR
        // isn't accurate enough yet to hand back as a real result - see the
        // /api/convert rejection below), but the handwriting-sample
        // collection pipeline (the banner below, and /api/handwriting-samples)
        // still needs that same image: it never depended on the server
        // echoing the file back, only on having it client-side. Reading it
        // here, before the convert call even starts, means that pipeline
        // keeps working whether or not the server accepts this upload as a
        // conversion.
        const isImageFile = /\.(png|jpe?g|webp|bmp|tiff?)$/i.test(file.name);
        if (isImageFile) {
            try {
                const base64 = await new Promise((resolve, reject) => {
                    const reader = new FileReader();
                    reader.onload = () => resolve(reader.result);
                    reader.onerror = reject;
                    reader.readAsDataURL(file);
                });
                setUploadedImage(file, base64);
            } catch (err) {
                console.error("Could not read image for handwriting preview:", err);
            }
        }

        try {
            const presetSelect = document.getElementById('preset-select');
            const preset = presetSelect ? presetSelect.value : 'alkanz_normal';
            const customRules = JSON.stringify(ruleManager.getRules());

            const formData = new FormData();
            formData.append('preset', preset);
            formData.append('custom_rules_json', customRules);

            if (isLargeFile) {
                const sizeMb = (file.size / (1024 * 1024)).toFixed(1);
                updateStatus(`Uploading large file ${file.name} (${sizeMb} MB)...`, true);
                showPreloader("Uploading Large File...", "Sending it straight to secure storage before conversion begins");

                // Previously uploaded straight from the browser to vercel.com
                // (via @vercel/blob/client). That repeatedly stalled for at
                // least one real user - on mobile data AND on their own home
                // Wi-Fi, with nothing else on this site affected - and turned
                // out to be a store-configuration mismatch (private access
                // requested on a store that only supports public), not a
                // network problem. So instead, every byte now goes browser -> our own domain
                // (api/chunked-upload.mjs), in small pieces safely under
                // Vercel's ~4.5MB function body limit, and gets reassembled
                // there - never one long direct connection to an outside host.
                const finalBlob = await uploadFileInChunks(file, (percent) => setPreloaderPercent(percent));
                formData.append('blob_url', finalBlob.url);
                formData.append('blob_filename', finalBlob.filename || file.name);
                showPreloader("Extracting & Converting Document...", "Applying Lisan al-Dawat rules and preserving original layout");
            } else {
                formData.append('file', file);
            }

            const response = await fetch('/api/convert', {
                method: 'POST',
                body: formData
            });

            const data = await safeJson(response);

            if (data.success) {
                let convertedText = data.converted_text || data.original_text || "";

                editor.setOutputText(convertedText);
                editor.setStats(data.replacements_count || 0);
                editor.setLowConfidenceSpans(data.low_confidence_spans || []);
                setLayoutBlocks(data.layout_blocks);
                setUploadedImage(data.image_base64 ? file : null, data.image_base64);

                if (!convertedText) {
                    updateStatus(`Document ${data.filename} loaded, but no selectable text was found.`, true);
                } else if (data.layout_blocks) {
                    updateStatus(`Document ${data.filename} extracted & converted - original layout available for export!`, false);
                } else {
                    updateStatus(`Document ${data.filename} extracted & converted successfully!`, false);
                }

                // Real, per-document stats for the post-upload summary (no
                // invented numbers): unmapped % is derived from the same
                // low_confidence_spans the confidence-view highlighting uses.
                if (convertedText) {
                    const totalChars = convertedText.length || 1;
                    const spans = data.low_confidence_spans || [];
                    const unmappedChars = spans.reduce((sum, s) => sum + Math.max(0, s[1] - s[0]), 0);
                    const unmappedPct = Math.min(100, Math.round((unmappedChars / totalChars) * 100));
                    const totalWords = convertedText.trim() ? convertedText.trim().split(/\s+/).length : 0;
                    document.dispatchEvent(new CustomEvent('lsd:conversion-complete', {
                        detail: {
                            filename: data.filename || file.name,
                            convertedPct: 100 - unmappedPct,
                            unmappedPct,
                            fixesApplied: data.replacements_count || 0,
                            totalWords,
                            unmappedWords: Math.round(totalWords * unmappedPct / 100)
                        }
                    }));
                }
            } else {
                // Not a blocking alert(): for an image or scanned PDF this is
                // an expected, informative rejection (see /api/convert), not
                // a crash - and a blocking alert would also step on the
                // handwriting banner this same upload may have just shown.
                const message = data.detail || "Could not process this document.";
                updateStatus(message, true);
                if (window.showToast) window.showToast(message, "error");
            }
        } catch (err) {
            console.error("File convert error:", err);
            alert("File convert request failed: " + err.message);
        } finally {
            hidePreloader();
            updateStatus("Ready for instant conversion", false);
        }
    }

    function setupActions() {
        const btnLoadSample = document.getElementById('btn-load-sample');
        const btnExportDocx = document.getElementById('btn-export-docx');
        const btnExportDocxLayout = document.getElementById('btn-export-docx-layout');
        const btnClearInput = document.getElementById('btn-clear-input');

        if (btnLoadSample) {
            btnLoadSample.addEventListener('click', () => loadSampleText());
        }

        if (btnExportDocx) {
            btnExportDocx.addEventListener('click', () => exportToDocx());
        }

        if (btnExportDocxLayout) {
            btnExportDocxLayout.addEventListener('click', () => exportToDocxLayout());
        }

        if (btnClearInput) {
            btnClearInput.addEventListener('click', () => {
                setLayoutBlocks(null);
                setUploadedImage(null, null);
                updateCanvasEmptyHint();
            });
        }
    }

    async function loadSampleText() {
        updateStatus("Loading sample text...", true);
        try {
            const res = await fetch('/api/sample');
            const data = await safeJson(res);
            if (data.success) {
                editor.setOutputText(data.converted_text || data.original_text);
                editor.setStats(data.replacements_count || 0);
                setLayoutBlocks(null);
                setUploadedImage(null, null);
            }
        } catch (e) {
            console.error("Sample load error:", e);
        } finally {
            updateStatus("Ready for instant conversion", false);
        }
    }

    async function exportToDocx() {
        const text = editor.getOutputText();
        if (!text) {
            alert("No text to export! Please convert or enter text first.");
            return;
        }

        const fontSelect = document.getElementById('font-select');
        const fontName = fontSelect ? fontSelect.value : "Amiri";

        const payload = {
            title: "Lisan al-Dawat Converted Document",
            text: text,
            font_name: fontName,
            font_size: 14
        };

        updateStatus("Generating Word document (.docx)...", true);

        try {
            const response = await fetch('/api/export-docx', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify(payload)
            });

            if (!response.ok) {
                throw new Error("Failed to create Word document");
            }

            const blob = await response.blob();
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `LSD_Converted_${Date.now()}.docx`;
            document.body.appendChild(a);
            a.click();
            a.remove();
            window.URL.revokeObjectURL(url);
        } catch (err) {
            console.error("Docx export error:", err);
            alert("Error exporting Word document: " + err.message);
        } finally {
            updateStatus("Ready for instant conversion", false);
        }
    }

    async function exportToDocxLayout() {
        if (!lastLayoutBlocks) {
            alert("No layout data available. Upload a text-layer PDF first - this option isn't available for pasted text, images, or Word/.txt files.");
            return;
        }

        const fontSelect = document.getElementById('font-select');
        const fontName = fontSelect ? fontSelect.value : "Amiri";

        const payload = {
            title: "Lisan al-Dawat Converted Document",
            layout_blocks: lastLayoutBlocks,
            font_name: fontName,
            font_size: 14
        };

        updateStatus("Generating layout-preserving Word document (.docx)...", true);

        try {
            const response = await fetch('/api/export-docx-layout', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });

            if (!response.ok) {
                const errData = await response.json().catch(() => ({}));
                throw new Error(errData.detail || "Failed to create Word document");
            }

            const blob = await response.blob();
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `LSD_Converted_Layout_${Date.now()}.docx`;
            document.body.appendChild(a);
            a.click();
            a.remove();
            window.URL.revokeObjectURL(url);
        } catch (err) {
            console.error("Layout docx export error:", err);
            alert("Error exporting Word document: " + err.message);
        } finally {
            updateStatus("Ready for instant conversion", false);
        }
    }

    function updateStatus(msg, isBusy) {
        const statusText = document.getElementById('status-text');
        if (statusText) statusText.textContent = msg;
    }
});
