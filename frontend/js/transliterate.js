/**
 * Phonetic English -> Lisan al Dawat (LSD) Transliteration Module.
 * Word-dictionary first (seed + community-approved via /api/rules/community?preset=phonetic_dictionary),
 * falls back to a best-effort phonetic rule conversion for unknown words (marked unverified).
 * 100% non-AI: dictionary lookup + deterministic letter rules.
 */

// Small, deliberately conservative seed dictionary. Only entries we're confident about.
// Everything else should be grown via the community "Add Word" -> admin review pipeline.
const PHONETIC_SEED_DICTIONARY = {
    "mane": "منے",
    "kehjo": "کھجو",
    "allah": "الله",
    "rasul": "رسول",
    "rasulullah": "رسول الله",
    "salam": "سلام",
    "salaam": "سلام"
};

// Longest-match-first digraph/letter rules for words not found in any dictionary.
// Standard Urdu/LSD-style Roman transliteration conventions. This is a best-effort
// fallback, not a verified source - output from it is flagged "unverified" in the UI.
const PHONETIC_FALLBACK_RULES = [
    // Aspirated digraphs
    ["kh", "کھ"], ["gh", "گھ"], ["jh", "جھ"], ["bh", "بھ"],
    ["dh", "دھ"], ["th", "تھ"], ["ph", "پھ"], ["rh", "ڑھ"],
    ["chh", "چھ"],
    // Other common digraphs
    ["sh", "ش"], ["zh", "ژ"], ["ch", "چ"],
    // Long vowels
    ["aa", "ا"], ["ee", "ی"], ["oo", "و"], ["ai", "ے"], ["au", "او"],
    // Single consonants
    ["b", "ب"], ["p", "پ"], ["t", "ت"], ["j", "ج"], ["h", "ہ"],
    ["d", "د"], ["r", "ر"], ["z", "ز"], ["s", "س"], ["g", "گ"],
    ["f", "ف"], ["q", "ق"], ["k", "ک"], ["l", "ل"], ["m", "م"],
    ["n", "ن"], ["w", "و"], ["v", "و"], ["y", "ی"], ["x", "کس"],
    // Vowels (short, approximate)
    ["a", ""], ["i", "ی"], ["u", "و"], ["e", "ے"], ["o", "و"]
];

const _sortedFallbackRules = [...PHONETIC_FALLBACK_RULES].sort((a, b) => b[0].length - a[0].length);

let _communityPhoneticDictionary = {};

function setCommunityPhoneticDictionary(dict) {
    _communityPhoneticDictionary = dict || {};
}

function getMergedPhoneticDictionary() {
    // Community-approved entries take precedence over the seed dictionary.
    return Object.assign({}, PHONETIC_SEED_DICTIONARY, _communityPhoneticDictionary);
}

function phoneticFallbackConvert(word) {
    let remaining = word.toLowerCase();
    let out = "";
    while (remaining.length > 0) {
        let matched = false;
        for (const [src, tgt] of _sortedFallbackRules) {
            if (remaining.startsWith(src)) {
                out += tgt;
                remaining = remaining.slice(src.length);
                matched = true;
                break;
            }
        }
        if (!matched) {
            out += remaining[0]; // Unknown character (digit, punctuation inside a word) - pass through
            remaining = remaining.slice(1);
        }
    }
    return out;
}

/**
 * Transliterates a word. Returns { text, verified }.
 * verified=true means it came from the dictionary (seed or community-approved).
 */
function transliterateWord(word) {
    const dict = getMergedPhoneticDictionary();
    const key = word.toLowerCase();
    if (Object.prototype.hasOwnProperty.call(dict, key)) {
        return { text: dict[key], verified: true };
    }
    return { text: phoneticFallbackConvert(word), verified: false };
}

/**
 * Transliterates a full phrase/sentence, preserving whitespace and punctuation between words.
 * Returns { html, plainText } where html wraps unverified words in a marker span.
 */
function transliterateText(text) {
    if (!text) return { html: "", plainText: "" };

    const tokens = text.split(/(\s+)/); // keep whitespace as separate tokens
    let html = "";
    let plainText = "";

    for (const tok of tokens) {
        if (/^\s+$/.test(tok) || tok === "") {
            html += tok;
            plainText += tok;
            continue;
        }

        // Split leading/trailing punctuation off the word core
        const match = tok.match(/^([^\w]*)([\w'-]*)([^\w]*)$/);
        const [, lead, core, trail] = match || ["", "", tok, ""];

        if (!core) {
            html += escapeHtml(tok);
            plainText += tok;
            continue;
        }

        const { text: converted, verified } = transliterateWord(core);
        plainText += lead + converted + trail;

        if (verified) {
            html += escapeHtml(lead) + escapeHtml(converted) + escapeHtml(trail);
        } else {
            html += escapeHtml(lead) +
                `<span class="phonetic-unverified" data-word="${escapeHtml(core)}" title="Unverified guess for '${escapeHtml(core)}' - click to suggest the correct spelling">${escapeHtml(converted)}</span>` +
                escapeHtml(trail);
        }
    }

    return { html, plainText };
}

function escapeHtml(str) {
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

window.PhoneticTransliterate = {
    transliterateText,
    transliterateWord,
    setCommunityPhoneticDictionary,
    getMergedPhoneticDictionary
};
