/**
 * Phonetic Typing Page Controller.
 * The dictionary (16,758-word base + community additions) lives only in our
 * database - nothing is shipped to the browser in bulk. As you type, this sends
 * the text to /api/phonetic/convert (debounced, with stale-request cancellation)
 * and renders back only the converted result. Wires the Add/Correct Word flow
 * into the shared suggestions pipeline (preset = "phonetic_dictionary").
 */

document.addEventListener('DOMContentLoaded', () => {
    const PHONETIC_PRESET = "phonetic_dictionary";

    const phoneticInput = document.getElementById('phonetic-input');
    const phoneticOutput = document.getElementById('phonetic-output');
    const btnPhoneticClear = document.getElementById('btn-phonetic-clear');
    const btnPhoneticCopy = document.getElementById('btn-phonetic-copy');
    const btnSwapDirection = document.getElementById('btn-swap-direction');
    const phoneticInputLabel = document.getElementById('phonetic-input-label');
    const phoneticOutputLabel = document.getElementById('phonetic-output-label');
    const phoneticInfoText = document.getElementById('phonetic-info-text');

    let direction = 'en-to-lsd'; // or 'lsd-to-en'

    function applyDirectionUI() {
        if (direction === 'en-to-lsd') {
            phoneticInput.setAttribute('dir', 'ltr');
            phoneticInput.classList.remove('font-amiri', 'text-xl');
            phoneticInput.classList.add('text-lg');
            phoneticInput.placeholder = 'Type phonetically, e.g. mane kehjo';
            phoneticOutput.setAttribute('dir', 'rtl');
            phoneticOutput.setAttribute('data-placeholder', 'Your transliteration will appear here...');
            phoneticInputLabel.innerHTML = '<span class="material-symbols-outlined text-body-md text-light-on-surface-variant" aria-hidden="true">keyboard</span> English (Phonetic)';
            phoneticOutputLabel.innerHTML = '<span class="material-symbols-outlined text-body-md text-light-primary" aria-hidden="true">auto_fix_high</span> Lisanul Dawat Output';
            phoneticInfoText.querySelector('span').textContent = 'Type English phonetically (e.g. "mane kehjo") - works for WhatsApp-style messages too - and see it transliterated into Lisanul Dawat live. A word shown with a dotted underline isn\'t in the dictionary yet, so it\'s left unchanged — click it to add the correct spelling and help grow the shared dictionary.';
        } else {
            phoneticInput.setAttribute('dir', 'rtl');
            phoneticInput.classList.add('font-amiri', 'text-xl');
            phoneticInput.classList.remove('text-lg');
            phoneticInput.placeholder = 'پیسٹ یا ٹائپ کریں...';
            phoneticOutput.setAttribute('dir', 'ltr');
            phoneticOutput.setAttribute('data-placeholder', 'Your phonetic guess will appear here...');
            phoneticInputLabel.innerHTML = '<span class="material-symbols-outlined text-body-md text-light-on-surface-variant" aria-hidden="true">auto_fix_high</span> Lisanul Dawat (Script)';
            phoneticOutputLabel.innerHTML = '<span class="material-symbols-outlined text-body-md text-light-primary" aria-hidden="true">keyboard</span> English (Phonetic) Output';
            phoneticInfoText.querySelector('span').textContent = 'Paste or type Lisanul Dawat script - e.g. from an old WhatsApp message - and see the phonetic English spelling live. A word shown with a dotted underline isn\'t in the dictionary yet, so it\'s left unchanged — click it to add the correct spelling and help grow the shared dictionary.';
        }
    }

    const modal = document.getElementById('phonetic-word-modal');
    const btnCloseModal = document.getElementById('btn-close-phonetic-modal');
    const btnCancelModal = document.getElementById('btn-cancel-phonetic-word');
    const btnSubmitModal = document.getElementById('btn-submit-phonetic-word');
    const englishField = document.getElementById('phonetic-word-english');
    const lsdField = document.getElementById('phonetic-word-lsd');
    const statusMsg = document.getElementById('phonetic-word-status-msg');

    // Debounced server-side conversion: the dictionary lives only in our database,
    // never sent to the browser. We send what's being typed and render back only
    // the converted result. Debouncing avoids a request per keystroke; the abort
    // controller cancels a stale in-flight request so an older response can't
    // overwrite a newer one if replies arrive out of order.
    let renderDebounceTimer = null;
    let renderAbortController = null;

    // The "Open in Converter" hand-off only ever makes sense with real
    // Lisanul Dawat script in hand -- which box holds that depends on which
    // direction is currently active (see applyDirectionUI/direction above).
    function getLsdScriptText() {
        return (direction === 'en-to-lsd' ? phoneticOutput.textContent : phoneticInput.value) || '';
    }

    function updateOpenConverterVisibility() {
        const btn = document.getElementById('btn-phonetic-open-converter');
        if (btn) btn.classList.toggle('hidden', !getLsdScriptText().trim());
    }

    function renderPhoneticOutput() {
        if (!phoneticInput || !phoneticOutput) return;
        if (renderDebounceTimer) clearTimeout(renderDebounceTimer);
        if (!phoneticInput.value) {
            if (renderAbortController) renderAbortController.abort();
            phoneticOutput.innerHTML = '';
            updateOpenConverterVisibility();
            return;
        }
        renderDebounceTimer = setTimeout(doRenderPhoneticOutput, 120);
    }

    async function doRenderPhoneticOutput() {
        const text = phoneticInput.value;
        if (!text) {
            phoneticOutput.innerHTML = '';
            updateOpenConverterVisibility();
            return;
        }
        if (renderAbortController) renderAbortController.abort();
        renderAbortController = new AbortController();
        try {
            const res = await fetch('/api/phonetic/convert', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    text,
                    direction: direction === 'en-to-lsd' ? 'forward' : 'reverse'
                }),
                signal: renderAbortController.signal
            });
            const data = await res.json();
            if (data.success) {
                phoneticOutput.innerHTML = data.html;
            }
        } catch (e) {
            if (e.name !== 'AbortError') console.error("Error converting phonetic text:", e);
        } finally {
            updateOpenConverterVisibility();
        }
    }

    if (phoneticInput) {
        phoneticInput.addEventListener('input', () => {
            renderPhoneticOutput();
            // In lsd-to-en mode the input box itself holds the LSD text, so
            // visibility can update immediately without waiting on the
            // debounced fetch above.
            updateOpenConverterVisibility();
        });
    }

    if (btnSwapDirection) {
        btnSwapDirection.addEventListener('click', () => {
            direction = (direction === 'en-to-lsd') ? 'lsd-to-en' : 'en-to-lsd';
            // Swap the current content over to the other box so a round trip is easy
            const prevInputValue = phoneticInput.value;
            const prevOutputText = phoneticOutput.textContent;
            phoneticInput.value = prevOutputText || '';
            applyDirectionUI();
            renderPhoneticOutput();
            updateOpenConverterVisibility();
        });
    }

    if (btnPhoneticClear) {
        btnPhoneticClear.addEventListener('click', () => {
            phoneticInput.value = '';
            renderPhoneticOutput();
            updateOpenConverterVisibility();
        });
    }

    const btnOpenConverter = document.getElementById('btn-phonetic-open-converter');
    if (btnOpenConverter) {
        btnOpenConverter.addEventListener('click', () => {
            const text = getLsdScriptText().trim();
            if (!text) return;
            sessionStorage.setItem('lsd_handoff_text', text);
            window.location.href = '/converter';
        });
    }

    applyDirectionUI();
    updateOpenConverterVisibility();

    if (btnPhoneticCopy) {
        btnPhoneticCopy.addEventListener('click', () => {
            const plain = phoneticOutput.textContent || '';
            navigator.clipboard.writeText(plain).then(() => {
                const orig = btnPhoneticCopy.innerHTML;
                btnPhoneticCopy.innerHTML = `<span class="material-symbols-outlined text-emerald-600" aria-hidden="true">check</span> Copied!`;
                setTimeout(() => { btnPhoneticCopy.innerHTML = orig; }, 1500);
            }).catch(err => console.error("Copy error:", err));
        });
    }

    // Click an unverified or community-added (unreviewed) word to open the Add/Correct modal prefilled
    if (phoneticOutput) {
        phoneticOutput.addEventListener('click', (e) => {
            const ambiguous = e.target.closest('.phonetic-ambiguous');
            if (ambiguous) {
                openAmbiguousPicker(ambiguous);
                return;
            }
            const span = e.target.closest('.phonetic-unverified, .phonetic-community');
            if (!span) return;
            if (direction === 'en-to-lsd') {
                // forward: data-word is the English core, span text is the guessed LSD
                openPhoneticModal(span.getAttribute('data-word') || '', span.textContent || '');
            } else {
                // reverse: data-lsd-word is the original LSD core, span text is the guessed English
                openPhoneticModal(span.textContent || '', span.getAttribute('data-lsd-word') || '');
            }
        });
    }

    // A word that genuinely matches more than one real entry (e.g. two Lisan
    // words that happen to sound the same when typed phonetically): a small
    // picker instead of the full modal, since the person usually just needs to
    // pick which one they meant, not write a correction from scratch.
    let activePicker = null;

    function closeAmbiguousPicker() {
        if (activePicker) {
            activePicker.remove();
            activePicker = null;
        }
        document.removeEventListener('click', onOutsideClick, true);
    }

    function onOutsideClick(e) {
        if (activePicker && !activePicker.contains(e.target)) closeAmbiguousPicker();
    }

    function openAmbiguousPicker(span) {
        closeAmbiguousPicker();
        let options;
        try {
            options = JSON.parse(span.getAttribute('data-options') || '[]');
        } catch (e) {
            options = [];
        }
        if (!options.length) return;

        const isForward = direction === 'en-to-lsd';
        // forward: data-word is the typed English core; options are candidate LSD spellings.
        // reverse: data-lsd-word is the typed LSD core; options are candidate English spellings.
        const core = isForward ? (span.getAttribute('data-word') || '') : (span.getAttribute('data-lsd-word') || '');

        const picker = document.createElement('div');
        picker.className = 'phonetic-picker';
        picker.innerHTML = `<div class="phonetic-picker-hint">More than one word matches - which did you mean?</div>`;

        options.forEach(opt => {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'phonetic-picker-option';
            if (isForward) {
                btn.setAttribute('dir', 'rtl');
                btn.classList.add('font-al-fatemi');
            }
            btn.textContent = opt;
            btn.addEventListener('click', () => pickAmbiguousOption(span, core, opt, isForward));
            picker.appendChild(btn);
        });

        const otherBtn = document.createElement('button');
        otherBtn.type = 'button';
        otherBtn.className = 'phonetic-picker-other';
        otherBtn.textContent = "None of these — suggest a spelling";
        otherBtn.addEventListener('click', () => {
            closeAmbiguousPicker();
            if (isForward) {
                openPhoneticModal(core, span.textContent || '');
            } else {
                openPhoneticModal(span.textContent || '', core);
            }
        });
        picker.appendChild(otherBtn);

        document.body.appendChild(picker);
        const rect = span.getBoundingClientRect();
        const pickerRect = picker.getBoundingClientRect();
        let top = rect.bottom + 6;
        let left = rect.left;
        if (left + pickerRect.width > window.innerWidth - 8) left = window.innerWidth - pickerRect.width - 8;
        if (top + pickerRect.height > window.innerHeight - 8) top = rect.top - pickerRect.height - 6;
        picker.style.top = `${Math.max(8, top)}px`;
        picker.style.left = `${Math.max(8, left)}px`;

        activePicker = picker;
        setTimeout(() => document.addEventListener('click', onOutsideClick, true), 0);
    }

    async function pickAmbiguousOption(span, core, chosen, isForward) {
        closeAmbiguousPicker();
        span.textContent = chosen;
        span.classList.remove('phonetic-ambiguous');
        span.removeAttribute('title');

        const payload = isForward
            ? { original_snippet: core.toLowerCase(), corrected_snippet: chosen }
            : { original_snippet: chosen.toLowerCase(), corrected_snippet: core };

        try {
            await fetch('/api/suggestions', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    ...payload,
                    context: "phonetic typing tab - picked from options",
                    preset: PHONETIC_PRESET
                })
            });
            if (window.showToast) window.showToast("Got it, thanks for confirming!", "success");
        } catch (e) {
            console.error("Error recording picked option:", e);
        }
    }

    function openPhoneticModal(englishWord, guessedLsd) {
        englishField.value = englishWord || '';
        lsdField.value = guessedLsd || '';
        statusMsg.classList.add('hidden');
        modal.classList.remove('hidden');
        lsdField.focus();
    }

    function closePhoneticModal() {
        modal.classList.add('hidden');
    }

    if (btnCloseModal) btnCloseModal.addEventListener('click', closePhoneticModal);
    if (btnCancelModal) btnCancelModal.addEventListener('click', closePhoneticModal);

    // A generic "Add Word" entry point even without clicking a specific guess
    window.openAddPhoneticWord = () => openPhoneticModal('', '');

    if (btnSubmitModal) {
        btnSubmitModal.addEventListener('click', async () => {
            const english = englishField.value.trim();
            const lsd = lsdField.value.trim();

            if (!english || !lsd) {
                statusMsg.textContent = "Please fill in both the English word and its Lisanul Dawat spelling.";
                statusMsg.className = "text-xs text-rose-600";
                statusMsg.classList.remove('hidden');
                return;
            }

            btnSubmitModal.disabled = true;
            btnSubmitModal.textContent = "Submitting...";

            try {
                const res = await fetch('/api/suggestions', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        original_snippet: english.toLowerCase(),
                        corrected_snippet: lsd,
                        context: "phonetic typing tab",
                        preset: PHONETIC_PRESET
                    })
                });
                const data = await res.json();
                if (data.success) {
                    statusMsg.textContent = "Thanks! It's live now — may be reviewed later.";
                    statusMsg.className = "text-xs text-emerald-700";
                    statusMsg.classList.remove('hidden');
                    setTimeout(() => {
                        closePhoneticModal();
                        if (window.showToast) window.showToast("Word added — it's live now, thank you!", "success");
                    }, 1000);
                } else {
                    statusMsg.textContent = "Error: " + (data.detail || "Could not submit.");
                    statusMsg.className = "text-xs text-rose-600";
                    statusMsg.classList.remove('hidden');
                }
            } catch (err) {
                statusMsg.textContent = "Network error: " + err.message;
                statusMsg.className = "text-xs text-rose-600";
                statusMsg.classList.remove('hidden');
            } finally {
                btnSubmitModal.disabled = false;
                btnSubmitModal.textContent = "Submit";
            }
        });
    }

});
