"""
One-time (idempotent) import of the curated Lisan al-Dawat phonetic dictionary into
the production Turso database. Replaces the old approach (scripts/build_phonetic_
dictionary.py, now retired) of shipping a static JS data file to the browser -
nothing about the dictionary lives on the frontend anymore.

Reads the same source xlsx and uses the same normalization/collision-resolution
logic as the retired script, but inserts rows into approved_rules (preset=
'phonetic_forward' / 'phonetic_reverse', trust_level='base') instead of writing a
JS file.

Safe to re-run: existing 'base' rows are updated in place; it never touches a
'community' or 'reviewed' row (those are live corrections from real people and
must not be clobbered by a re-import of the base list).

Usage:
    TURSO_DATABASE_URL=... TURSO_AUTH_TOKEN=... python3 scripts/import_phonetic_dictionary.py [path/to/lisan-words-roman.xlsx]
"""
import os
import re
import sys
import time
import urllib.parse
from collections import defaultdict

import openpyxl
import requests

DEFAULT_SRC = "/tmp/claude-0/s/010482275449/scratchpad/lisan-words-roman.xlsx"
BATCH_SIZE = 100


def normalize(s):
    if not s:
        return ""
    s = s.lower().strip()
    s = re.sub(r"[^a-z]", "", s)
    s = s.replace("aa", "a").replace("ee", "i").replace("oo", "u")
    s = re.sub(r"(.)\1+", r"\1", s)  # collapse doubled/tripled letters
    return s


def load_rows(src):
    wb = openpyxl.load_workbook(src, read_only=True, data_only=True)
    ws = wb["Transliteration"]
    return list(ws.iter_rows(min_row=2, values_only=True))


def resolve_dictionaries(rows):
    forward_candidates = defaultdict(list)  # normalized key -> [(lisan_word, freq)]
    reverse_candidates = defaultdict(list)  # lisan_word -> [(roman, freq)]

    for row in rows:
        _idx, lisan, roman, simpler, other, _source, freq = row
        if not lisan:
            continue
        freq = freq or 0

        spellings = set()
        for s in (roman, simpler, other):
            if not s:
                continue
            for part in re.split(r"[,/;]", s):
                part = part.strip()
                if part:
                    spellings.add(part)

        for spelling in spellings:
            key = normalize(spelling)
            if key:
                forward_candidates[key].append((lisan, freq))

        if roman:
            reverse_candidates[lisan].append((roman.strip(), freq))

    forward = {key: max(c, key=lambda x: x[1])[0] for key, c in forward_candidates.items()}
    reverse = {lisan: max(c, key=lambda x: x[1])[0] for lisan, c in reverse_candidates.items()}
    return forward, reverse


class _TursoImporter:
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


def batched_upsert(client, preset, pairs):
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    items = list(pairs.items())
    total = len(items)
    for i in range(0, total, BATCH_SIZE):
        chunk = items[i:i + BATCH_SIZE]
        values_sql = ", ".join(["(?, ?, ?, ?, 'base')"] * len(chunk))
        args = []
        for src, tgt in chunk:
            args.extend([src, tgt, preset, now])
        sql = (
            "INSERT INTO approved_rules (source_pattern, target_pattern, preset, added_at, trust_level) "
            f"VALUES {values_sql} "
            "ON CONFLICT(source_pattern, preset) DO UPDATE SET target_pattern = excluded.target_pattern, added_at = excluded.added_at "
            "WHERE approved_rules.trust_level = 'base'"
        )
        client.execute(sql, args)
        print(f"  {preset}: {min(i + BATCH_SIZE, total)}/{total}")


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SRC
    database_url = os.environ["TURSO_DATABASE_URL"]
    auth_token = os.environ["TURSO_AUTH_TOKEN"]

    rows = load_rows(src)
    forward, reverse = resolve_dictionaries(rows)
    print(f"source rows: {len(rows)}")
    print(f"forward (normalized roman -> lisan) entries: {len(forward)}")
    print(f"reverse (lisan -> roman) entries: {len(reverse)}")

    client = _TursoImporter(database_url, auth_token)

    print("Importing forward dictionary...")
    batched_upsert(client, "phonetic_forward", forward)
    print("Importing reverse dictionary...")
    batched_upsert(client, "phonetic_reverse", reverse)
    print("Done.")


if __name__ == "__main__":
    main()
