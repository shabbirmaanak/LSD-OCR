"""
Seeds the Phonetic typing tool's dictionary from Lisanly's own word list: for every
Lisan al-Dawat word Lisanly already knows, guesses one plausible English spelling
(backend/lisan_translit.py) and loads it into approved_rules at trust_level=
'community' - same as a live, unreviewed suggestion someone typed in by hand. It
shows with the "not yet reviewed, click to correct" marker already built into the
phonetic tool, never as if it were verified, and the admin review page is how these
turn into real ('reviewed') entries over time.

This is meant to be re-run as Lisanly's dictionary grows (new words added there show
up here too), not a one-off: it only ever adds rows for a (source_pattern,
target_pattern, preset) triple that does not exist yet (ON CONFLICT ... DO NOTHING),
so it never overwrites a 'base' or 'reviewed' row, and never overwrites a 'community'
row either - including one this same script added on an earlier run, or one a real
person submitted by hand. A real correction, submitted through the normal "Suggest a
fix" flow, always wins; if this job runs again, it simply leaves that word alone and
only fills in gaps. When the guesser genuinely produces more than one Lisan word for
the same English spelling, both now get inserted as separate rows - the Phonetic
tool shows that as a small pick-list instead of silently keeping only the most
frequent word and losing the rest.

Reads words from a secret-gated endpoint (api/lisanly-words-dump.cjs) - not from
Lisanly's database directly, so this never needs Lisanly's own DB credentials, only
LSD-OCR's own (for the final write) and a seed secret (for the read). That endpoint
and its LISANLY_SEED_SECRET env var are removed between runs (nothing permanent
should sit on the live site reading another project's database): before the next
run, re-add api/lisanly-words-dump.cjs and its vercel.json build/route entries (see
git history for this script's commit for the exact file), set a fresh
LISANLY_SEED_SECRET on Vercel, deploy, run this script, then remove both again.

Usage:
    TURSO_DATABASE_URL=... TURSO_AUTH_TOKEN=... \\
    python3 scripts/seed_phonetic_from_lisanly.py \\
        --base https://tools.iqrapedia.in --secret <LISANLY_SEED_SECRET> \\
        [--dry-run] [--sample 30] [--limit N]

--dry-run prints stats and a sample of (lisan word, freq, guessed spelling) triples
without writing anything, so guess quality can be checked before committing to the
full run. --limit caps how many words are read (for a quick dry run); omit it for a
real run to go through the whole list.
"""
import argparse
import os
import sys
import time
import urllib.parse
from typing import Dict

import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from lisan_translit import candidate  # noqa: E402
from phonetic_normalize import normalize_key  # noqa: E402

PAGE_SIZE = 2000
BATCH_SIZE = 100


def fetch_words(base, secret, limit=None):
    """Yields (word, freq) pairs, highest freq first, as Lisanly's words table has them."""
    offset, total, seen = 0, None, 0
    while total is None or offset < total:
        page = min(PAGE_SIZE, (limit - seen)) if limit else PAGE_SIZE
        if limit and page <= 0:
            return
        resp = requests.get(
            base.rstrip("/") + "/api/lisanly/words-dump",
            params={"limit": page, "offset": offset},
            headers={"x-seed-secret": secret},
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        total = data["total"]
        rows = data["words"]
        if not rows:
            return
        for word, freq in rows:
            yield word, freq or 0
            seen += 1
        offset += len(rows)


def build_dictionaries(words):
    """forward: normalized guessed key -> every distinct Lisan word whose guess
    collapses to that key (almost always exactly one; more than one when the
    guesser honestly can't tell two real words apart from their English spelling
    alone - approved_rules can now hold all of them, and the lookup shows those
    as a pick-list instead of silently keeping only the most frequent and losing
    the rest).
    reverse: Lisan word -> its own guessed Roman spelling."""
    forward = {}  # key -> [(lisan, freq), ...]
    reverse = {}
    samples = []
    skipped = 0
    for lisan, freq in words:
        guess = candidate(lisan)
        if not guess:
            skipped += 1
            continue
        key = normalize_key(guess)
        if not key:
            skipped += 1
            continue
        forward.setdefault(key, []).append((lisan, freq))
        reverse.setdefault(lisan, guess)
        if len(samples) < 2000:
            samples.append((lisan, freq, guess, key))
    return forward, reverse, samples, skipped


class _TursoClient:
    def __init__(self, database_url, auth_token):
        parsed = urllib.parse.urlparse(database_url)
        scheme = "https" if parsed.scheme in ("libsql", "wss", "https") else "http"
        self._url = f"{scheme}://{parsed.netloc}/v1/execute"
        self._headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else {}

    def execute(self, sql, args, retries=4):
        wire_args = [{"type": "text", "value": str(a)} for a in args]
        body = {"stmt": {"sql": sql, "args": wire_args, "named_args": [], "want_rows": False}}
        last_exc = None
        for attempt in range(retries):
            try:
                resp = requests.post(self._url, json=body, headers=self._headers, timeout=60)
                if resp.ok:
                    return resp.json()
                if resp.status_code in (502, 503, 504) and attempt < retries - 1:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise RuntimeError(f"Turso request failed ({resp.status_code}): {resp.text[:500]}")
            except requests.exceptions.RequestException as e:
                last_exc = e
                if attempt < retries - 1:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise
        raise last_exc or RuntimeError("Turso request failed after retries")


def seed(client, preset, pairs, refresh=False):
    """pairs: [(source_pattern, target_pattern), ...] - a source_pattern may repeat
    with different targets when the guesser honestly produces more than one Lisan
    word for the same key (that's now allowed to coexist; approved_rules' unique
    key is (source_pattern, target_pattern, preset), not just (source_pattern,
    preset)). Never overwrites a 'base' or 'reviewed' row.
    refresh=False: only fills gaps (ON CONFLICT DO NOTHING) - the first-run behaviour.
    refresh=True: also re-guesses rows that are still 'community' trust (an improved
    guesser replaces its own earlier guesses). Since the target is now part of the
    unique key, an improved guess that changes the target doesn't just overwrite the
    old row in place - first it deletes any 'community' row at a touched source whose
    target isn't one this run actually produced for that source, so a stale guess is
    replaced rather than left dangling as an extra, wrong pick-list option. A real
    admin-reviewed or base row is still never touched either way."""
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    total = len(pairs)

    if refresh:
        by_source: Dict[str, set] = {}
        for src, tgt in pairs:
            by_source.setdefault(src, set()).add(tgt)
        sources = list(by_source.keys())
        for i, src in enumerate(sources):
            keep = by_source[src]
            placeholders = ", ".join(["?"] * len(keep))
            client.execute(
                f"DELETE FROM approved_rules WHERE source_pattern = ? AND preset = ? "
                f"AND trust_level = 'community' AND target_pattern NOT IN ({placeholders})",
                [src, preset, *keep],
            )
            if (i + 1) % 1000 == 0 or i + 1 == len(sources):
                print(f"  {preset}: cleaning stale guesses {i + 1}/{len(sources)}")

    conflict = (
        "DO UPDATE SET added_at = excluded.added_at WHERE approved_rules.trust_level = 'community'"
        if refresh else "DO NOTHING"
    )
    added = 0
    for i in range(0, total, BATCH_SIZE):
        chunk = pairs[i:i + BATCH_SIZE]
        values_sql = ", ".join(["(?, ?, ?, ?, 'community')"] * len(chunk))
        args = []
        for src, tgt in chunk:
            args.extend([src, tgt, preset, now])
        sql = (
            "INSERT INTO approved_rules (source_pattern, target_pattern, preset, added_at, trust_level) "
            f"VALUES {values_sql} "
            f"ON CONFLICT(source_pattern, target_pattern, preset) {conflict}"
        )
        client.execute(sql, args)
        added += len(chunk)
        print(f"  {preset}: {min(i + BATCH_SIZE, total)}/{total}")
    return added


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="site base URL, e.g. https://tools.iqrapedia.in")
    ap.add_argument("--secret", required=True, help="LISANLY_SEED_SECRET value")
    ap.add_argument("--limit", type=int, default=None, help="cap how many words to read (omit for all)")
    ap.add_argument("--dry-run", action="store_true", help="print stats/samples only, write nothing")
    ap.add_argument("--sample", type=int, default=30, help="how many sample guesses to print")
    ap.add_argument("--refresh", action="store_true",
                     help="also re-guess rows still at 'community' trust (e.g. after improving "
                          "lisan_translit.py); never touches a 'base' or 'reviewed' row")
    args = ap.parse_args()

    print("Fetching words from Lisanly (via the seed proxy)...")
    words = list(fetch_words(args.base, args.secret, args.limit))
    print(f"fetched {len(words)} words")

    forward, reverse, samples, skipped = build_dictionaries(words)
    collisions = sum(1 for entries in forward.values() if len({l for l, _ in entries}) > 1)
    print(f"forward distinct keys: {len(forward)} ({collisions} of them map to more than one "
          f"Lisan word - these now all get inserted as pick-list options instead of one winning)")
    print(f"reverse (lisan -> guessed-roman) candidate entries: {len(reverse)}")
    print(f"skipped (no usable guess): {skipped}")

    if args.dry_run:
        print(f"\n--- sample of {min(args.sample, len(samples))} guesses (lisan, freq, guess, normalized) ---")
        step = max(1, len(samples) // max(1, args.sample))
        for lisan, freq, guess, key in samples[::step][:args.sample]:
            print(f"  {lisan}  (freq {freq})  ->  {guess}   [key: {key}]")
        print("\nDry run only - nothing written. Re-run without --dry-run to write to approved_rules.")
        return

    database_url = os.environ["TURSO_DATABASE_URL"]
    auth_token = os.environ["TURSO_AUTH_TOKEN"]
    client = _TursoClient(database_url, auth_token)

    forward_pairs = [
        (key, lisan)
        for key, entries in forward.items()
        for lisan in {l for l, _ in entries}  # dedupe in case a word appeared twice
    ]
    reverse_pairs = list(reverse.items())

    print("\nSeeding forward dictionary (community trust)...")
    fwd_added = seed(client, "phonetic_forward", forward_pairs, args.refresh)
    print("Seeding reverse dictionary (community trust)...")
    rev_added = seed(client, "phonetic_reverse", reverse_pairs, args.refresh)
    print(f"\nDone. forward rows attempted: {fwd_added}, reverse rows attempted: {rev_added} "
          f"(existing rows for any word were left untouched).")


if __name__ == "__main__":
    main()
