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

    const modal = document.getElementById('phonetic-word-modal');
    const btnCloseModal = document.getElementById('btn-close-phonetic-modal');
    const btnCancelModal = document.getElementById('btn-cancel-phonetic-word');
    const btnSubmitModal = document.getElementById('btn-submit-phonetic-word');
    const englishField = document.getElementById('phonetic-word-english');
    const lsdField = document.getElementById('phonetic-word-lsd');
    const statusMsg = document.getElementById('phonetic-word-status-msg');

    const ACTIVE_TAB_CLASSES = ['bg-[#0f4c81]', 'text-white'];
    const INACTIVE_TAB_CLASSES = ['bg-white', 'hover:bg-[#f3ede3]', 'text-slate-700', 'border', 'border-[#d8d0c2]'];

    function activateTab(tab) {
        if (tab === 'phonetic') {
            panelDocument.classList.add('hidden');
            panelPhonetic.classList.remove('hidden');
            tabBtnPhonetic.classList.remove(...INACTIVE_TAB_CLASSES);
            tabBtnPhonetic.classList.add(...ACTIVE_TAB_CLASSES);
            tabBtnDocument.classList.remove(...ACTIVE_TAB_CLASSES);
            tabBtnDocument.classList.add(...INACTIVE_TAB_CLASSES);
        } else {
            panelPhonetic.classList.add('hidden');
            panelDocument.classList.remove('hidden');
            tabBtnDocument.classList.remove(...INACTIVE_TAB_CLASSES);
            tabBtnDocument.classList.add(...ACTIVE_TAB_CLASSES);
            tabBtnPhonetic.classList.remove(...ACTIVE_TAB_CLASSES);
            tabBtnPhonetic.classList.add(...INACTIVE_TAB_CLASSES);
        }
    }

    if (tabBtnDocument) tabBtnDocument.addEventListener('click', () => activateTab('document'));
    if (tabBtnPhonetic) tabBtnPhonetic.addEventListener('click', () => activateTab('phonetic'));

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
        const { html } = window.PhoneticTransliterate.transliterateText(phoneticInput.value);
        phoneticOutput.innerHTML = html;
    }

    if (phoneticInput) {
        phoneticInput.addEventListener('input', renderPhoneticOutput);
    }

    if (btnPhoneticClear) {
        btnPhoneticClear.addEventListener('click', () => {
            phoneticInput.value = '';
            renderPhoneticOutput();
        });
    }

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
            openPhoneticModal(span.getAttribute('data-word') || '', span.textContent || '');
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
                    setTimeout(closePhoneticModal, 1200);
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
