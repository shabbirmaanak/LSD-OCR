/**
 * Phonetic Typing Tab Controller.
 * Wires the tab switcher, live transliteration, and the Add/Correct Word flow
 * into the shared suggestions pipeline (preset = "phonetic_dictionary").
 */

document.addEventListener('DOMContentLoaded', () => {
    const PHONETIC_PRESET = "phonetic_dictionary";

    const tabBtnDocument = document.getElementById('tab-btn-document');
    const tabBtnPhonetic = document.getElementById('tab-btn-phonetic');
    const panelDocument = document.getElementById('panel-document');
    const panelPhonetic = document.getElementById('panel-phonetic');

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
            phoneticInputLabel.innerHTML = '<i class="fa-solid fa-font text-slate-500"></i> English (Phonetic)';
            phoneticOutputLabel.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles text-emerald-700"></i> Lisanul Dawat Output';
            phoneticInfoText.querySelector('span').textContent = 'Type English phonetically (e.g. "mane kehjo") - works for WhatsApp-style messages too - and see it transliterated into Lisanul Dawat live. Words shown with a dotted underline are unverified best-guesses — click one to correct it and help grow the shared dictionary.';
        } else {
            phoneticInput.setAttribute('dir', 'rtl');
            phoneticInput.classList.add('font-amiri', 'text-xl');
            phoneticInput.classList.remove('text-lg');
            phoneticInput.placeholder = 'پیسٹ یا ٹائپ کریں...';
            phoneticOutput.setAttribute('dir', 'ltr');
            phoneticOutput.setAttribute('data-placeholder', 'Your phonetic guess will appear here...');
            phoneticInputLabel.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles text-slate-500"></i> Lisanul Dawat (Script)';
            phoneticOutputLabel.innerHTML = '<i class="fa-solid fa-font text-emerald-700"></i> English (Phonetic) Output';
            phoneticInfoText.querySelector('span').textContent = 'Paste or type Lisanul Dawat script - e.g. from an old WhatsApp message - and see a phonetic English guess live. Words shown with a dotted underline are unverified best-guesses — click one to correct it and help grow the shared dictionary.';
        }
    }

    const modal = document.getElementById('phonetic-word-modal');
    const btnCloseModal = document.getElementById('btn-close-phonetic-modal');
    const btnCancelModal = document.getElementById('btn-cancel-phonetic-word');
    const btnSubmitModal = document.getElementById('btn-submit-phonetic-word');
    const englishField = document.getElementById('phonetic-word-english');
    const lsdField = document.getElementById('phonetic-word-lsd');
    const statusMsg = document.getElementById('phonetic-word-status-msg');

    const ACTIVE_TAB_CLASSES = ['bg-[#0f4c81]', 'text-white'];
    const INACTIVE_TAB_CLASSES = ['text-slate-500', 'hover:text-slate-800', 'hover:bg-[#f3ede3]'];
    const btnLoadSample = document.getElementById('btn-load-sample');

    function activateTab(tab) {
        if (tab === 'phonetic') {
            panelDocument.classList.add('hidden');
            panelPhonetic.classList.remove('hidden');
            tabBtnPhonetic.classList.remove(...INACTIVE_TAB_CLASSES);
            tabBtnPhonetic.classList.add(...ACTIVE_TAB_CLASSES);
            tabBtnDocument.classList.remove(...ACTIVE_TAB_CLASSES);
            tabBtnDocument.classList.add(...INACTIVE_TAB_CLASSES);
            if (btnLoadSample) btnLoadSample.classList.add('hidden');
        } else {
            panelPhonetic.classList.add('hidden');
            panelDocument.classList.remove('hidden');
            tabBtnDocument.classList.remove(...INACTIVE_TAB_CLASSES);
            tabBtnDocument.classList.add(...ACTIVE_TAB_CLASSES);
            tabBtnPhonetic.classList.remove(...ACTIVE_TAB_CLASSES);
            tabBtnPhonetic.classList.add(...INACTIVE_TAB_CLASSES);
            if (btnLoadSample) btnLoadSample.classList.remove('hidden');
        }
    }

    if (tabBtnDocument) tabBtnDocument.addEventListener('click', () => activateTab('document'));
    if (tabBtnPhonetic) tabBtnPhonetic.addEventListener('click', () => activateTab('phonetic'));

    // Lets the landing page's tool cards link straight into a specific tab,
    // e.g. /converter?tab=phonetic
    const requestedTab = new URLSearchParams(window.location.search).get('tab');
    if (requestedTab === 'phonetic') activateTab('phonetic');

    async function loadCommunityPhoneticDictionary() {
        try {
            const res = await fetch(`/api/rules/community?preset=${encodeURIComponent(PHONETIC_PRESET)}`);
            const data = await res.json();
            if (data.success) {
                window.PhoneticTransliterate.setCommunityPhoneticDictionary(data.rules || {});
                renderPhoneticOutput();
            }
        } catch (e) {
            console.error("Error loading phonetic dictionary:", e);
        }
    }

    function renderPhoneticOutput() {
        if (!phoneticInput || !phoneticOutput) return;
        const { html } = direction === 'en-to-lsd'
            ? window.PhoneticTransliterate.transliterateText(phoneticInput.value)
            : window.PhoneticTransliterate.transliterateTextReverse(phoneticInput.value);
        phoneticOutput.innerHTML = html;
    }

    if (phoneticInput) {
        phoneticInput.addEventListener('input', renderPhoneticOutput);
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
        });
    }

    if (btnPhoneticClear) {
        btnPhoneticClear.addEventListener('click', () => {
            phoneticInput.value = '';
            renderPhoneticOutput();
        });
    }

    applyDirectionUI();

    if (btnPhoneticCopy) {
        btnPhoneticCopy.addEventListener('click', () => {
            const plain = phoneticOutput.textContent || '';
            navigator.clipboard.writeText(plain).then(() => {
                const orig = btnPhoneticCopy.innerHTML;
                btnPhoneticCopy.innerHTML = `<i class="fa-solid fa-check text-emerald-600"></i> Copied!`;
                setTimeout(() => { btnPhoneticCopy.innerHTML = orig; }, 1500);
            }).catch(err => console.error("Copy error:", err));
        });
    }

    // Click an unverified word to open the Add/Correct modal prefilled
    if (phoneticOutput) {
        phoneticOutput.addEventListener('click', (e) => {
            const span = e.target.closest('.phonetic-unverified');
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
                    statusMsg.textContent = "Thanks! Submitted for review.";
                    statusMsg.className = "text-xs text-emerald-700";
                    statusMsg.classList.remove('hidden');
                    setTimeout(() => {
                        closePhoneticModal();
                        if (window.showToast) window.showToast("Word submitted for review — thank you!", "success");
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

    loadCommunityPhoneticDictionary();
});
