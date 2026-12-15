"""
A statistical (not neural, not AI/LLM) transliteration model: learns, from real
examples of (Lisan al-Dawat word, its actual English spelling), which Roman letter
clusters each Lisan letter tends to produce, then uses that learned table to guess a
spelling for a BRAND NEW word it has never seen - the thing backend/lisan_translit.py
cannot do, since that module only ever applies hand-written rules.

The method is the classical one used for name/word transliteration before neural
nets existed (the same family as Phonetisaurus/m2m-aligner): expectation-
maximization (EM) over a letter-to-substring alignment model, trained once on this
project's own trusted (base + admin-reviewed) phonetic dictionary entries, then run
in reverse with a Viterbi search to transliterate new English-typed input back into
Lisan al-Dawat script.

Training data: approved_rules rows with preset='phonetic_reverse' and trust_level in
('base', 'reviewed') - i.e. the original curated 16,758-word dictionary plus any word
since corrected by a real person through the admin review page. Never trained on
'community' (unreviewed, possibly wrong) rows.
"""
import json
import math
import re
from collections import Counter, defaultdict

MAXLEN = 3  # longest Roman-letter cluster one Lisan letter may emit
MINLEN = 1  # every Lisan letter must produce at least one Roman letter - without this
            # floor, EM finds "free" zero-width emissions and the decoder pads output
            # with them endlessly, since nothing then penalizes extra letters
EPS = 1e-6  # smoothing floor so no alignment path is ever exactly impossible
_TASHKEEL = re.compile(r"[ً-ٰٟۖ-ۭ]")
_NON_LETTERS = re.compile(r"[^ء-ۿ]")
_TATWEEL = "ـ"
START, END = "<s>", "</s>"


def lisan_letters(word):
    """The bare Lisan base letters of a word, harakat and punctuation stripped."""
    out = []
    for c in word:
        if c == _TATWEEL or _TASHKEEL.match(c) or _NON_LETTERS.match(c):
            continue
        out.append(c)
    return out


def roman_letters(s):
    return re.sub(r"[^a-z]", "", s.lower())


class Model:
    def __init__(self, emit, bigram, vocab):
        self.emit = emit      # {lisan_char: {roman_substr: prob}}
        self.bigram = bigram  # {prev_lisan_char: {lisan_char: prob}}
        self.vocab = vocab    # list of distinct lisan letters seen in training

    # ---------- training ----------

    @classmethod
    def train(cls, pairs, iters=8, verbose=True):
        """pairs: [(lisan_word, roman_spelling), ...]. Returns a trained Model."""
        examples = []
        vocab = set()
        for lisan, roman in pairs:
            L = lisan_letters(lisan)
            R = roman_letters(roman)
            if not L or not R:
                continue
            examples.append((L, R))
            vocab.update(L)

        emit = defaultdict(lambda: defaultdict(float))
        # seed every (letter, substring) combination that could ever be used when
        # aligning THIS word's letters against THIS word's own Roman spelling
        for L, R in examples:
            m = len(R)
            for c in L:
                for j in range(m + 1):
                    for k in range(MINLEN, min(MAXLEN, m - j) + 1):
                        emit[c][R[j:j + k]] = 1.0

        for it in range(iters):
            counts = defaultdict(lambda: defaultdict(float))
            total_ll = 0.0
            for L, R in examples:
                n, m = len(L), len(R)
                # alpha[i][j] = prob of aligning first i letters to first j roman chars
                alpha = [[0.0] * (m + 1) for _ in range(n + 1)]
                alpha[0][0] = 1.0
                for i in range(1, n + 1):
                    c = L[i - 1]
                    row = emit[c]
                    for j in range(m + 1):
                        s = 0.0
                        for k in range(MINLEN, min(MAXLEN, j) + 1):
                            s += alpha[i - 1][j - k] * row.get(R[j - k:j], EPS)
                        alpha[i][j] = s
                beta = [[0.0] * (m + 1) for _ in range(n + 1)]
                beta[n][m] = 1.0
                for i in range(n - 1, -1, -1):
                    c = L[i]
                    row = emit[c]
                    for j in range(m, -1, -1):
                        s = 0.0
                        for k in range(MINLEN, min(MAXLEN, m - j) + 1):
                            s += row.get(R[j:j + k], EPS) * beta[i + 1][j + k]
                        beta[i][j] = s
                z = alpha[n][m]
                if z <= 0:
                    continue
                total_ll += math.log(z)
                for i in range(n):
                    c = L[i]
                    row = emit[c]
                    for j in range(m + 1):
                        if alpha[i][j] == 0.0:
                            continue
                        for k in range(MINLEN, min(MAXLEN, m - j) + 1):
                            sub = R[j:j + k]
                            p = row.get(sub, EPS)
                            weight = alpha[i][j] * p * beta[i + 1][j + k] / z
                            if weight > 0:
                                counts[c][sub] += weight
            for c, dist in counts.items():
                tot = sum(dist.values())
                if tot > 0:
                    emit[c] = {sub: v / tot for sub, v in dist.items()}
            if verbose:
                print(f"  EM iter {it + 1}/{iters}: avg log-likelihood = {total_ll / max(1, len(examples)):.3f}")

        # letter bigram model, for scoring which Lisan letter sequences look plausible
        bigram_counts = defaultdict(Counter)
        for L, _ in examples:
            seq = [START] + L + [END]
            for a, b in zip(seq, seq[1:]):
                bigram_counts[a][b] += 1
        bigram = {}
        for a, dist in bigram_counts.items():
            tot = sum(dist.values()) + len(vocab) + 1  # add-1 smoothing
            bigram[a] = defaultdict(lambda t=tot: 1.0 / t, {b: (v + 1) / tot for b, v in dist.items()})

        return cls({c: dict(d) for c, d in emit.items()}, bigram, sorted(vocab))

    # ---------- persistence ----------

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump({
                "emit": self.emit,
                "bigram": {a: dict(d) for a, d in self.bigram.items()},
                "vocab": self.vocab,
            }, f, ensure_ascii=False)

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        bigram = {a: defaultdict(lambda: EPS, dd) for a, dd in d["bigram"].items()}
        return cls(d["emit"], bigram, d["vocab"])

    # ---------- decoding (the new capability: guess an unseen word) ----------

    def transliterate(self, roman_input, beam=30):
        """Best-guess Lisan al-Dawat spelling for a brand-new, never-seen English-typed
        word, via Viterbi search over (position in input, last letter emitted). Every
        letter consumes at least one Roman character, so the search always terminates
        in at most len(R) steps - no risk of padding with free silent letters."""
        R = roman_letters(roman_input)
        m = len(R)
        if not m:
            return ""
        bigram_floor = 1.0 / (len(self.vocab) + 1)

        # state: (j, last_letter) -> (best_log_prob, letters_so_far)
        beams = {(0, START): (0.0, [])}
        for _ in range(m):
            nxt = {}
            for (j, last), (lp, letters) in beams.items():
                if j >= m:
                    continue
                for c in self.vocab:
                    row = self.emit.get(c)
                    if not row:
                        continue
                    big = self.bigram.get(last, {}).get(c, bigram_floor)
                    if big <= 0:
                        continue
                    maxk = min(MAXLEN, m - j)
                    for k in range(MINLEN, maxk + 1):
                        sub = R[j:j + k]
                        p = row.get(sub)
                        if not p:
                            continue
                        score = lp + math.log(p) + math.log(big)
                        key = (j + k, c)
                        cur = nxt.get(key)
                        if cur is None or cur[0] < score:
                            nxt[key] = (score, letters + [c])
            if not nxt:
                break
            # keep only the best `beam` states per position j (prune for speed)
            by_j = defaultdict(list)
            for (j, last), v in nxt.items():
                by_j[j].append(((j, last), v))
            pruned = {}
            for j, items in by_j.items():
                items.sort(key=lambda kv: -kv[1][0])
                for k, v in items[:beam]:
                    pruned[k] = v
            beams = pruned

        best = None
        for (j, last), (lp, letters) in beams.items():
            if j != m:
                continue
            end_bonus = math.log(self.bigram.get(last, {}).get(END, bigram_floor))
            score = lp + end_bonus
            if best is None or score > best[0]:
                best = (score, letters)
        if best is None:
            return ""
        return "".join(best[1])
