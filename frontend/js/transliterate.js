/**
 * Phonetic English -> Lisan al Dawat (LSD) Transliteration Module.
 * Word-dictionary only (16,758-word static dictionary + community-approved via
 * /api/rules/community?preset=phonetic_dictionary): a word not in the dictionary
 * is shown exactly as typed (unchanged), marked unverified, rather than guessed
 * at with letter-by-letter rules - a wrong guess reads as a real answer, while
 * the original word makes it obvious nothing matched and invites a correction.
 * 100% non-AI: dictionary lookup only.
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

let _communityPhoneticDictionary = {};
// Normalized keys (English side) of community entries still awaiting admin review -
// live already, but shown with a different marker than the trusted dictionary.
let _communityUnreviewedKeys = new Set();

function setCommunityPhoneticDictionary(dict, unreviewedWords) {
    _communityPhoneticDictionary = dict || {};
    _communityUnreviewedKeys = new Set((unreviewedWords || []).map(normalizePhoneticKey));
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

function _getUnreviewedLsdWords() {
    // Script words whose English source is still at 'community' trust - derived from
    // the community dictionary plus the set of unreviewed English keys.
    const lsdWords = new Set();
    for (const englishWord in _communityPhoneticDictionary) {
        if (!Object.prototype.hasOwnProperty.call(_communityPhoneticDictionary, englishWord)) continue;
        if (_communityUnreviewedKeys.has(normalizePhoneticKey(englishWord))) {
            lsdWords.add(_communityPhoneticDictionary[englishWord]);
        }
    }
    return lsdWords;
}

/**
 * Reverse direction: Lisanul Dawat script -> English phonetic spelling.
 * Returns { text, trust } where trust is 'dictionary' (the curated word list -
 * fully trusted), 'community' (added by someone, live immediately, not yet
 * admin-reviewed) or 'none' (not found - shown exactly as typed).
 */
function transliterateWordReverse(word) {
    const reverseDict = getReverseDictionary();
    if (Object.prototype.hasOwnProperty.call(reverseDict, word)) {
        const trust = _getUnreviewedLsdWords().has(word) ? "community" : "dictionary";
        return { text: reverseDict[word], trust };
    }
    return { text: word, trust: "none" };
}

/**
 * Transliterates a word. Returns { text, trust } where trust is 'dictionary' (the
 * curated word list or an admin-reviewed community correction - fully trusted),
 * 'community' (someone just added it, live immediately, not yet admin-reviewed)
 * or 'none' (not in the dictionary - shown exactly as typed, not guessed at).
 */
function transliterateWord(word) {
    const dict = getMergedPhoneticDictionary();
    const key = normalizePhoneticKey(word);
    if (key && Object.prototype.hasOwnProperty.call(dict, key)) {
        const trust = _communityUnreviewedKeys.has(key) ? "community" : "dictionary";
        return { text: dict[key], trust };
    }
    return { text: word, trust: "none" };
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

        const { text: converted, trust } = transliterateWordReverse(core);
        plainText += lead + converted + trail;

        if (trust === "dictionary") {
            html += escapeHtml(lead) + escapeHtml(converted) + escapeHtml(trail);
        } else if (trust === "community") {
            html += escapeHtml(lead) +
                `<span class="phonetic-community" data-word="${escapeHtml(converted)}" data-lsd-word="${escapeHtml(core)}" title="Added by the community, not yet reviewed - click to confirm or correct it">${escapeHtml(converted)}</span>` +
                escapeHtml(trail);
        } else {
            html += escapeHtml(lead) +
                `<span class="phonetic-unverified" data-word="${escapeHtml(converted)}" data-lsd-word="${escapeHtml(core)}" title="Not in the dictionary yet - click to add the correct spelling">${escapeHtml(converted)}</span>` +
                escapeHtml(trail);
        }
    }

    return { html, plainText };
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

        const { text: converted, trust } = transliterateWord(core);
        plainText += lead + converted + trail;

        if (trust === "dictionary") {
            html += escapeHtml(lead) + escapeHtml(converted) + escapeHtml(trail);
        } else if (trust === "community") {
            html += escapeHtml(lead) +
                `<span class="phonetic-community" data-word="${escapeHtml(core)}" title="'${escapeHtml(core)}' was added by the community, not yet reviewed - click to confirm or correct it">${escapeHtml(converted)}</span>` +
                escapeHtml(trail);
        } else {
            html += escapeHtml(lead) +
                `<span class="phonetic-unverified" data-word="${escapeHtml(core)}" title="'${escapeHtml(core)}' isn't in the dictionary yet - click to suggest the correct spelling">${escapeHtml(converted)}</span>` +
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
