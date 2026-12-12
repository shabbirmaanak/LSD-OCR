/**
 * Phonetic English -> Lisan al Dawat (LSD) Transliteration Module.
 * Word-dictionary first (16,758-word static dictionary + community-approved via
 * /api/rules/community?preset=phonetic_dictionary), falls back to a best-effort
 * phonetic rule conversion for unknown words (marked unverified).
 * 100% non-AI: dictionary lookup + deterministic letter rules.
 *
 * Spelling-variant handling: people type the same word differently ("chu"/"CHU"/
 * "choo"). Every lookup normalizes the typed word first (lowercase, fold long-vowel
 * digraphs aa/ee/oo down to a/i/u, collapse doubled letters) before matching, and the
 * static dictionary's keys were normalized the same way when it was built - see
 * scripts/build_phonetic_dictionary.py.
 */

// Small, deliberately conservative seed dictionary. Only entries we're confident about.
// Kept as a tiny override on top of the big static dictionary below.
const PHONETIC_SEED_DICTIONARY = {
    "mane": "منے",
    "kehjo": "کھجو",
    "allah": "الله",
    "rasul": "رسول",
    "rasulullah": "رسول الله",
    "salam": "سلام",
    "salaam": "سلام",
    "ekdum": "ايكدم",
    "ekdam": "ايكدم"
};

function normalizePhoneticKey(word) {
    if (!word) return "";
    let s = word.toLowerCase().replace(/[^a-z]/g, "");
    s = s.replace(/aa/g, "a").replace(/ee/g, "i").replace(/oo/g, "u");
    s = s.replace(/(.)\1+/g, "$1"); // collapse doubled/tripled letters
    return s;
}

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
    // Precedence, lowest to highest: the big static word list (16,758 words, normalized
    // keys) -> the tiny hand-picked seed dictionary -> community-approved corrections.
    // All keys are normalized so spelling variants ("chu"/"CHU"/"choo") share one entry.
    const merged = {};
    const staticData = window.PHONETIC_DICTIONARY_DATA || {};
    for (const key in staticData) {
        if (Object.prototype.hasOwnProperty.call(staticData, key)) {
            merged[key] = staticData[key];
        }
    }
    for (const word in PHONETIC_SEED_DICTIONARY) {
        if (Object.prototype.hasOwnProperty.call(PHONETIC_SEED_DICTIONARY, word)) {
            merged[normalizePhoneticKey(word)] = PHONETIC_SEED_DICTIONARY[word];
        }
    }
    for (const word in _communityPhoneticDictionary) {
        if (Object.prototype.hasOwnProperty.call(_communityPhoneticDictionary, word)) {
            merged[normalizePhoneticKey(word)] = _communityPhoneticDictionary[word];
        }
    }
    return merged;
}

function getReverseDictionary() {
    // Lisan al-Dawat script -> canonical Roman spelling. The big static word list
    // already carries one canonical Roman spelling per script word (the most common
    // one seen in real books); community corrections (lsd spelling -> english word)
    // override it on a match. Last write wins on duplicate LSD spellings.
    const reverse = {};
    const staticReverse = window.PHONETIC_REVERSE_DATA || {};
    for (const lsdWord in staticReverse) {
        if (Object.prototype.hasOwnProperty.call(staticReverse, lsdWord)) {
            reverse[lsdWord] = staticReverse[lsdWord];
        }
    }
    for (const englishWord in PHONETIC_SEED_DICTIONARY) {
        if (!Object.prototype.hasOwnProperty.call(PHONETIC_SEED_DICTIONARY, englishWord)) continue;
        reverse[PHONETIC_SEED_DICTIONARY[englishWord]] = englishWord;
    }
    for (const englishWord in _communityPhoneticDictionary) {
        if (!Object.prototype.hasOwnProperty.call(_communityPhoneticDictionary, englishWord)) continue;
        reverse[_communityPhoneticDictionary[englishWord]] = englishWord;
    }
    return reverse;
}

// Best-effort single-character reverse map (Lisanul Dawat/Urdu-style script -> Roman).
// Lossy by nature (several English letters can produce the same script letter) - this
// is a fallback for words not already in the dictionary, same philosophy as the forward direction.
const REVERSE_FALLBACK_CHARS = {
    "ا": "aa", "آ": "aa", "ب": "b", "پ": "p", "ت": "t", "ٹ": "t", "ث": "s",
    "ج": "j", "چ": "ch", "ح": "h", "خ": "kh", "د": "d", "ڈ": "d", "ذ": "z",
    "ر": "r", "ڑ": "r", "ز": "z", "ژ": "zh", "س": "s", "ش": "sh", "ص": "s",
    "ض": "z", "ط": "t", "ظ": "z", "ع": "", "غ": "gh", "ف": "f", "ق": "q",
    "ک": "k", "گ": "g", "ل": "l", "م": "m", "ن": "n", "ں": "n", "و": "o",
    "ہ": "h", "ھ": "h", "ء": "'", "ی": "i", "ے": "e", "ئ": "i", "ؤ": "o"
};

function phoneticReverseFallbackConvert(word) {
    let out = "";
    for (const ch of word) {
        if (Object.prototype.hasOwnProperty.call(REVERSE_FALLBACK_CHARS, ch)) {
            out += REVERSE_FALLBACK_CHARS[ch];
        } else if (/[ً-ْٰ]/.test(ch)) {
            // Arabic diacritics/harakat - skip, no Roman equivalent in this scheme
        } else {
            out += ch; // unknown character (digit, Latin, punctuation) - pass through
        }
    }
    return out;
}

/**
 * Reverse direction: Lisanul Dawat script -> English phonetic guess.
 * Returns { text, verified }.
 */
function transliterateWordReverse(word) {
    const reverseDict = getReverseDictionary();
    if (Object.prototype.hasOwnProperty.call(reverseDict, word)) {
        return { text: reverseDict[word], verified: true };
    }
    return { text: phoneticReverseFallbackConvert(word), verified: false };
}

/**
 * Transliterates a word. Returns { text, verified }.
 * verified=true means it came from the dictionary (static word list, seed, or
 * community-approved) via a normalized spelling match.
 */
function transliterateWord(word) {
    const dict = getMergedPhoneticDictionary();
    const key = normalizePhoneticKey(word);
    if (key && Object.prototype.hasOwnProperty.call(dict, key)) {
        return { text: dict[key], verified: true };
    }
    return { text: phoneticFallbackConvert(word), verified: false };
}

/**
 * Transliterates a full LSD phrase/sentence back to English phonetics, preserving
 * whitespace. Returns { html, plainText }, same shape as transliterateText.
 */
function transliterateTextReverse(text) {
    if (!text) return { html: "", plainText: "" };

    const tokens = text.split(/(\s+)/);
    let html = "";
    let plainText = "";

    for (const tok of tokens) {
        if (/^\s+$/.test(tok) || tok === "") {
            html += tok;
            plainText += tok;
            continue;
        }

        const match = tok.match(/^([^؀-ۿ\w]*)([؀-ۿ]*)([^؀-ۿ\w]*)$/);
        const [, lead, core, trail] = match || ["", "", tok, ""];

        if (!core) {
            html += escapeHtml(tok);
            plainText += tok;
            continue;
        }

        const { text: converted, verified } = transliterateWordReverse(core);
        plainText += lead + converted + trail;

        if (verified) {
            html += escapeHtml(lead) + escapeHtml(converted) + escapeHtml(trail);
        } else {
            html += escapeHtml(lead) +
                `<span class="phonetic-unverified" data-word="${escapeHtml(converted)}" data-lsd-word="${escapeHtml(core)}" title="Unverified guess - click to correct it">${escapeHtml(converted)}</span>` +
                escapeHtml(trail);
        }
    }

    return { html, plainText };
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
    transliterateTextReverse,
    transliterateWordReverse,
    setCommunityPhoneticDictionary,
    getMergedPhoneticDictionary,
    getReverseDictionary
};
