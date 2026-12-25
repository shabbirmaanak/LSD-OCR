/**
 * Editor Module for Non-AI Alkanz Converter
 */

function escapeHtml(s) {
    return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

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

        // Lisanly spelling review: same read-only-overlay pattern as the
        // confidence view above, but each mark opens a popover with real
        // suggestions (from /api/lisanly/check) instead of just a tooltip,
        // since a spelling issue - unlike a decode-confidence flag - has a
        // concrete fix to offer.
        this.spellingView = document.getElementById('output-spelling-view');
        this.spellToggleBtn = document.getElementById('btn-toggle-spelling');
        this.spellToggleLabel = document.getElementById('spelling-toggle-label');
        this.spellPopover = document.getElementById('spell-popover');
        this.spellIssues = [];
        this.showingSpellingView = false;
        this.activeSpellIssue = -1;
        this.ignoredSpellWords = this._loadIgnoredWords();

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
        if (this.spellToggleBtn) {
            this.spellToggleBtn.addEventListener('click', () => this.toggleSpellingView());
        }
        if (this.spellingView) {
            this.spellingView.addEventListener('click', (e) => {
                const mark = e.target.closest('mark[data-i]');
                if (mark) this.openSpellPopover(parseInt(mark.dataset.i, 10));
            });
        }
        if (this.spellPopover) {
            this.spellPopover.addEventListener('click', (e) => this._onSpellPopoverClick(e));
        }

        if (this.output) {
            // A direct edit (typing, not a setOutputText() call) invalidates
            // the tracked spans the exact same way - otherwise a later
            // toggle to the highlight view would mark the wrong letters.
            this.output.addEventListener('input', () => {
                this.setLowConfidenceSpans([]);
                this.setSpellIssues([]);
            });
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
        // The two read-only overlays sit in the same spot, stacked on the
        // editor - only one can be visible at a time, or their marks would
        // overlap each other on screen.
        if (this.showingConfidenceView) this.showSpellingView(false);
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

    /**
     * `issues` is the Lisanly check API's `issues` array: [{start, end,
     * word, type, suggestions, reason}, ...] - character offsets into the
     * *current* output text, each a word the dictionary flagged. Call with
     * [] (the default whenever output text comes from anywhere but a fresh
     * check - typing, or any setOutputText() call, which always resets this
     * the same way confidence spans are reset) since stale issues would no
     * longer line up with different text.
     */
    setSpellIssues(issues) {
        this.spellIssues = Array.isArray(issues) ? issues : [];
        this.closeSpellPopover();
        if (this.spellToggleBtn) {
            const has = this.spellIssues.length > 0;
            this.spellToggleBtn.classList.toggle('hidden', !has);
            this.spellToggleBtn.classList.toggle('flex', has);
        }
        if (this.spellToggleLabel) {
            const n = this.spellIssues.length;
            this.spellToggleLabel.textContent = `${n} spelling issue${n === 1 ? '' : 's'}`;
        }
        if (this.spellIssues.length === 0 && this.showingSpellingView) {
            this.showSpellingView(false);
        } else if (this.showingSpellingView) {
            this.renderSpellingView();
        }
    }

    toggleSpellingView() {
        this.showSpellingView(!this.showingSpellingView);
    }

    showSpellingView(show) {
        this.showingSpellingView = show && this.spellIssues.length > 0;
        if (this.showingSpellingView) this.showConfidenceView(false);
        if (!this.showingSpellingView) this.closeSpellPopover();
        if (this.output) this.output.classList.toggle('hidden', this.showingSpellingView);
        if (this.spellingView) this.spellingView.classList.toggle('hidden', !this.showingSpellingView);
        if (this.spellToggleBtn) {
            this.spellToggleBtn.classList.toggle('text-rose-900', this.showingSpellingView);
        }
        if (this.showingSpellingView) this.renderSpellingView();
    }

    renderSpellingView() {
        if (!this.spellingView || !this.output) return;
        const text = this.output.value || '';
        const issues = this.spellIssues
            .map((x, i) => ({ ...x, _i: i }))
            .filter((x) => x.start >= 0 && x.end <= text.length && x.end > x.start)
            .sort((a, b) => a.start - b.start);
        let html = '';
        let pos = 0;
        for (const x of issues) {
            if (x.start < pos) continue; // overlapping issue: skip, keep the earlier one
            html += escapeHtml(text.slice(pos, x.start));
            const cls = 'spell-issue' + (x.type !== 'spelling' ? ' spell-issue-style' : '');
            html += `<mark class="${cls}" data-i="${x._i}" title="Click for a suggestion">${escapeHtml(text.slice(x.start, x.end))}</mark>`;
            pos = x.end;
        }
        html += escapeHtml(text.slice(pos));
        this.spellingView.innerHTML = html;
    }

    /* ---- Spelling suggestion popover ---- */

    _spellLabel(x) {
        if (x.type === 'english') return 'English word';
        if (x.type === 'hint') return 'Arabic word';
        if (x.type === 'style') return 'House style';
        if (x.type === 'form') return 'Letter form';
        return (x.suggestions && x.suggestions.length) ? 'Spelling' : 'Unknown word';
    }

    _spellReason(x) {
        const r = x.reason || {};
        if (x.type === 'english') return 'English word. Write it in Lisan al-Dawat letters:';
        if (x.type === 'hint') return 'This is an Arabic word. Did you mean the Lisan al-Dawat word?';
        if (x.type === 'style') return `The newest books write <span class="font-al-fatemi">${escapeHtml(r.to || '')}</span>.`;
        if (x.type === 'form') {
            if (r.kind === 'letter') return `Lisan al-Dawat writes <span class="font-al-fatemi">${escapeHtml(r.to || '')}</span> here, not <span class="font-al-fatemi">${escapeHtml(r.from || '')}</span>.`;
            if (r.kind === 'hamza') return 'This word is written with a hamza.';
            return 'Same word, written in a different letter form.';
        }
        return (x.suggestions && x.suggestions.length) ? 'Did you mean:' : 'No close match. Is it a name or a new word?';
    }

    openSpellPopover(i) {
        const x = this.spellIssues[i];
        if (!x || !this.spellPopover) return;
        this.activeSpellIssue = i;
        const n = this.spellIssues.length;
        const suggestions = x.suggestions || [];
        this.spellPopover.innerHTML = `
            <button type="button" data-a="close" aria-label="Close" class="absolute top-2 right-2.5 w-6 h-6 flex items-center justify-center rounded-full text-slate-400 hover:text-slate-700 hover:bg-stone-100 text-sm">&times;</button>
            <div class="text-[11px] font-bold uppercase tracking-wide ${x.type !== 'spelling' ? 'text-[#0d7a73]' : 'text-rose-600'}">${escapeHtml(this._spellLabel(x))}</div>
            <div dir="rtl" class="font-al-fatemi text-2xl text-slate-800 line-through decoration-rose-500 decoration-2">${escapeHtml(x.word)}</div>
            <p class="text-xs text-slate-500">${this._spellReason(x)}</p>
            ${suggestions.length ? `<div dir="rtl" class="flex flex-wrap gap-1.5">${suggestions.map((w, j) => `<button type="button" data-s="${j}" class="font-al-fatemi text-lg px-3 py-1 rounded-lg bg-[#1d4d90] hover:bg-[#123766] text-white">${escapeHtml(w)}</button>`).join('')}</div>` : ''}
            <div class="flex items-center gap-2 pt-0.5">
                <button type="button" data-a="ignore" class="text-xs font-semibold text-slate-500 hover:text-slate-800 px-2 py-1 rounded-lg hover:bg-stone-100">Ignore</button>
                <button type="button" data-a="suggest-fix" class="text-xs font-semibold text-[#8a6a1e] hover:underline px-2 py-1">Suggest a fix</button>
            </div>
            <div class="flex items-center justify-between text-[11px] text-slate-400 pt-1 border-t border-stone-100">
                <span>Lisanly</span>
                ${n > 1 ? `<span class="flex items-center gap-1"><button type="button" data-a="prev" class="px-1 text-[#1d4d90] font-bold">&#8249;</button>${i + 1} of ${n}<button type="button" data-a="next" class="px-1 text-[#1d4d90] font-bold">&#8250;</button></span>` : ''}
            </div>`;
        this.spellPopover.classList.remove('hidden');
        this._placeSpellPopover(i);
    }

    closeSpellPopover() {
        this.activeSpellIssue = -1;
        if (this.spellPopover) {
            this.spellPopover.classList.add('hidden');
            this.spellPopover.innerHTML = '';
        }
    }

    _placeSpellPopover(i) {
        if (!this.spellPopover || !this.spellingView) return;
        const mark = this.spellingView.querySelector(`mark[data-i="${i}"]`);
        const container = this.spellPopover.offsetParent || this.spellingView.parentElement;
        if (!mark || !container) return;
        const mr = mark.getBoundingClientRect();
        const cr = container.getBoundingClientRect();
        const pw = this.spellPopover.offsetWidth || 288;
        let left = mr.left - cr.left;
        left = Math.max(0, Math.min(left, container.clientWidth - pw));
        this.spellPopover.style.left = `${left}px`;
        this.spellPopover.style.top = `${mr.bottom - cr.top + 6}px`;
    }

    _onSpellPopoverClick(e) {
        const btn = e.target.closest('button');
        if (!btn) return;
        const i = this.activeSpellIssue;
        const x = this.spellIssues[i];
        if (btn.dataset.s != null && x) { this.applySpellSuggestion(i, x.suggestions[parseInt(btn.dataset.s, 10)]); return; }
        const a = btn.dataset.a;
        if (a === 'close') { this.closeSpellPopover(); return; }
        if (a === 'next') { this.openSpellPopover((i + 1) % this.spellIssues.length); return; }
        if (a === 'prev') { this.openSpellPopover((i - 1 + this.spellIssues.length) % this.spellIssues.length); return; }
        if (!x) return;
        if (a === 'ignore') { this.ignoreSpellIssue(i); return; }
        if (a === 'suggest-fix') {
            this.closeSpellPopover();
            document.dispatchEvent(new CustomEvent('lisanly:suggest-fix', { detail: { word: x.word } }));
        }
    }

    _bareWord(w) {
        return String(w || '').replace(/[\u064B-\u0670\u06D6-\u06ED]/g, '');
    }

    _loadIgnoredWords() {
        try { return new Set(JSON.parse(localStorage.getItem('lisanly_ignored_words') || '[]')); }
        catch (e) { return new Set(); }
    }

    _saveIgnoredWords() {
        try { localStorage.setItem('lisanly_ignored_words', JSON.stringify(Array.from(this.ignoredSpellWords))); }
        catch (e) { /* storage unavailable - ignoring still works for this session */ }
    }

    ignoreSpellIssue(i) {
        const x = this.spellIssues[i];
        if (!x) return;
        this.ignoredSpellWords.add(this._bareWord(x.word));
        this._saveIgnoredWords();
        const bare = this._bareWord(x.word);
        this.spellIssues = this.spellIssues.filter((y) => this._bareWord(y.word) !== bare);
        this.closeSpellPopover();
        this.setSpellIssues(this.spellIssues);
        if (this.showingSpellingView) this.renderSpellingView();
    }

    /** Replaces one flagged word directly in the output text (same patch-in-
     * place approach as the Lisanly browser extension), then shifts every
     * later issue's offsets by the length difference - avoids a full
     * setOutputText() reset + a fresh round trip to /api/lisanly/check for
     * every single click. */
    applySpellSuggestion(i, word) {
        const x = this.spellIssues[i];
        if (!x || !word || !this.output) return;
        const text = this.output.value || '';
        if (text.slice(x.start, x.end) !== x.word) { this.closeSpellPopover(); return; } // text moved on
        this.output.value = text.slice(0, x.start) + word + text.slice(x.end);
        const delta = word.length - (x.end - x.start);
        this.spellIssues = this.spellIssues
            .filter((y) => y !== x)
            .map((y) => (y.start > x.start ? { ...y, start: y.start + delta, end: y.end + delta } : y));
        this.closeSpellPopover();
        if (this.spellToggleLabel) {
            const n = this.spellIssues.length;
            this.spellToggleLabel.textContent = `${n} spelling issue${n === 1 ? '' : 's'}`;
        }
        if (this.spellIssues.length === 0) { this.showSpellingView(false); if (this.spellToggleBtn) this.spellToggleBtn.classList.add('hidden'); }
        else this.renderSpellingView();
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
        // low-confidence spans and spelling issues (they're character
        // offsets into the old text) - a fresh PDF conversion re-sets
        // confidence spans right after this via setLowConfidenceSpans, and
        // app.js kicks off a fresh /api/lisanly/check for spelling issues.
        this.setLowConfidenceSpans([]);
        this.setSpellIssues([]);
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
                btn.innerHTML = `<span class="material-symbols-outlined text-emerald-400" aria-hidden="true">check</span> <span>Copied!</span>`;
                setTimeout(() => { btn.innerHTML = orig; }, 2000);
            })
            .catch(err => console.error("Clipboard copy error:", err));
    }
}

window.TextEditor = TextEditor;
