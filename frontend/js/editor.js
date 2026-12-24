/**
 * Editor Module for Non-AI Alkanz Converter
 */

class TextEditor {
    constructor(inputId, outputId, fontSelectId, statsId) {
        this.input = document.getElementById(inputId);
        this.output = document.getElementById(outputId);
        this.fontSelect = document.getElementById(fontSelectId);
        this.stats = document.getElementById(statsId);

        this.confidenceView = document.getElementById('output-confidence-view');
        this.confidenceToggleBtn = document.getElementById('btn-toggle-confidence');
        this.confidenceToggleLabel = document.getElementById('confidence-toggle-label');
        this.lowConfidenceSpans = [];
        this.showingConfidenceView = false;

        this.init();
    }

    init() {
        if (this.input) {
            this.input.setAttribute('dir', 'rtl');
            this.input.style.direction = 'rtl';
            this.input.style.textAlign = 'right';
        }
        if (this.output) {
            this.output.setAttribute('dir', 'rtl');
            this.output.style.direction = 'rtl';
            this.output.style.textAlign = 'right';
        }

        if (this.fontSelect && this.output) {
            this.fontSelect.addEventListener('change', (e) => {
                const font = e.target.value;
                this.setFont(font);
            });
        }

        const btnCopy = document.getElementById('btn-copy-text');
        if (btnCopy) {
            btnCopy.addEventListener('click', () => this.copyToClipboard());
        }

        const btnClear = document.getElementById('btn-clear-input');
        if (btnClear) {
            btnClear.addEventListener('click', () => {
                if (this.input) this.input.value = '';
                if (this.output) this.output.value = '';
                this.setStats(0);
                this.setLowConfidenceSpans([]);
            });
        }

        if (this.confidenceToggleBtn) {
            this.confidenceToggleBtn.addEventListener('click', () => this.toggleConfidenceView());
        }

        if (this.output) {
            // A direct edit (typing, not a setOutputText() call) invalidates
            // the tracked spans the exact same way - otherwise a later
            // toggle to the highlight view would mark the wrong letters.
            this.output.addEventListener('input', () => this.setLowConfidenceSpans([]));
        }
    }

    /**
     * `spans` is the API's `low_confidence_spans`: [[start, end], ...]
     * character offsets into the *current* output text, each covering a
     * letter the decoder's shape-matcher wasn't fully sure about (see
     * backend/legacy_font_decoder.py's decode_glyph_run). Call with []
     * (the default whenever output text comes from anywhere but a fresh
     * PDF conversion - typing, pasting, the sample text, fix-spaced,
     * reverse order) to hide the toggle, since stale spans would no
     * longer line up with different text.
     */
    setLowConfidenceSpans(spans) {
        this.lowConfidenceSpans = Array.isArray(spans) ? spans : [];
        if (this.confidenceToggleBtn) {
            const has = this.lowConfidenceSpans.length > 0;
            this.confidenceToggleBtn.classList.toggle('hidden', !has);
            this.confidenceToggleBtn.classList.toggle('flex', has);
        }
        if (this.confidenceToggleLabel) {
            const n = this.lowConfidenceSpans.length;
            this.confidenceToggleLabel.textContent = `${n} uncertain letter${n === 1 ? '' : 's'}`;
        }
        if (this.lowConfidenceSpans.length === 0 && this.showingConfidenceView) {
            this.showConfidenceView(false);
        } else if (this.showingConfidenceView) {
            this.renderConfidenceView();
        }
    }

    toggleConfidenceView() {
        this.showConfidenceView(!this.showingConfidenceView);
    }

    showConfidenceView(show) {
        this.showingConfidenceView = show && this.lowConfidenceSpans.length > 0;
        if (this.output) this.output.classList.toggle('hidden', this.showingConfidenceView);
        if (this.confidenceView) this.confidenceView.classList.toggle('hidden', !this.showingConfidenceView);
        if (this.confidenceToggleBtn) {
            this.confidenceToggleBtn.classList.toggle('text-amber-900', this.showingConfidenceView);
        }
        if (this.showingConfidenceView) this.renderConfidenceView();
    }

    renderConfidenceView() {
        if (!this.confidenceView || !this.output) return;
        const text = this.output.value || '';
        const escapeHtml = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
        const spans = [...this.lowConfidenceSpans].sort((a, b) => a[0] - b[0]);
        let html = '';
        let pos = 0;
        for (const [start, end] of spans) {
            if (start < pos || end > text.length || end <= start) continue;
            html += escapeHtml(text.slice(pos, start));
            html += `<mark class="low-confidence-letter" title="The decoder wasn't fully sure about this - a different letter scored close behind.">${escapeHtml(text.slice(start, end))}</mark>`;
            pos = end;
        }
        html += escapeHtml(text.slice(pos));
        this.confidenceView.innerHTML = html;
    }

    setFont(fontName) {
        if (!this.output) return;
        if (fontName === 'Amiri') {
            this.output.style.fontFamily = "'Amiri', 'Traditional Arabic', serif";
        } else if (fontName === 'Scheherazade New') {
            this.output.style.fontFamily = "'Scheherazade New', 'Amiri', serif";
        } else if (fontName === 'Arial') {
            this.output.style.fontFamily = "Arial, sans-serif";
        } else {
            this.output.style.fontFamily = `'${fontName}', 'Amiri', 'Scheherazade New', serif`;
        }
    }

    getInputText() {
        if (this.output && this.output.value) return this.output.value;
        return this.input ? this.input.value : "";
    }

    setInputText(val) {
        if (this.input) this.input.value = val;
        if (this.output) this.output.value = val;
    }

    setOutputText(val) {
        if (this.output) this.output.value = val;
        // Any direct text replacement invalidates previously-tracked
        // low-confidence spans (they're character offsets into the old
        // text) - a fresh PDF conversion re-sets them right after this,
        // via its own setLowConfidenceSpans call.
        this.setLowConfidenceSpans([]);
    }

    getOutputText() {
        return this.output ? this.output.value : "";
    }

    setStats(replacementsCount) {
        if (this.stats) {
            this.stats.innerHTML = `<span>${replacementsCount} Replacements Made</span>`;
        }
    }

    copyToClipboard() {
        if (!this.output || !this.output.value) return;
        navigator.clipboard.writeText(this.output.value)
            .then(() => {
                const btn = document.getElementById('btn-copy-text');
                const orig = btn.innerHTML;
                btn.innerHTML = `<i class="fa-solid fa-check text-emerald-400"></i> <span>Copied!</span>`;
                setTimeout(() => { btn.innerHTML = orig; }, 2000);
            })
            .catch(err => console.error("Clipboard copy error:", err));
    }
}

window.TextEditor = TextEditor;
