"""
Trains backend/translit_model.py's statistical transliteration model on this
project's own trusted phonetic dictionary entries (the 'reverse' preset: Lisan word ->
its real English spelling), and saves the trained model to backend/translit_model.json
so the app can load it without retraining.

Re-run this after real corrections accumulate through the admin review page (more
'reviewed' rows = better training data) - that is the whole point of building Thing A
first: it keeps feeding this.

Usage:
    TURSO_DATABASE_URL=... TURSO_AUTH_TOKEN=... python3 scripts/train_translit_model.py [--eval]
"""
import argparse
import json
import os
import random
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from translit_model import Model  # noqa: E402

OUT_PATH = os.path.join(os.path.dirname(__file__), "..", "backend", "translit_model.json")


def fetch_pairs():
    database_url = os.environ["TURSO_DATABASE_URL"]
    auth_token = os.environ["TURSO_AUTH_TOKEN"]
    parsed = urllib.parse.urlparse(database_url)
    scheme = "https" if parsed.scheme in ("libsql", "wss", "https") else "http"
    endpoint = f"{scheme}://{parsed.netloc}/v1/execute"
    sql = ("SELECT source_pattern, target_pattern FROM approved_rules "
           "WHERE preset='phonetic_reverse' AND trust_level IN ('base','reviewed')")
    body = json.dumps({"stmt": {"sql": sql, "args": [], "named_args": [], "want_rows": True}}).encode()
    req = urllib.request.Request(endpoint, data=body,
                                  headers={"Authorization": f"Bearer {auth_token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.loads(r.read().decode())
    return [[c["value"] for c in row] for row in d["result"]["rows"]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval", action="store_true", help="hold out 10%% to report exact/close accuracy")
    ap.add_argument("--iters", type=int, default=10)
    args = ap.parse_args()

    print("Fetching trusted (Lisan word -> English spelling) pairs from the database...")
    pairs = fetch_pairs()
    print(f"{len(pairs)} trusted pairs")

    if args.eval:
        random.seed(42)
        random.shuffle(pairs)
        n_test = max(1, len(pairs) // 10)
        test, train = pairs[:n_test], pairs[n_test:]
        model = Model.train(train, iters=args.iters)
        strip_v = lambda s: "".join(c for c in s if c not in "اويةہھءؤئعآ")
        exact = close = 0
        for lisan, roman in test:
            pred = model.transliterate(roman)
            ok = pred == lisan
            exact += ok
            if not ok:
                close += strip_v(pred) == strip_v(lisan)
        print(f"held-out exact match: {exact}/{len(test)} = {exact / len(test) * 100:.1f}%")
        print(f"held-out consonant-skeleton match: {exact + close}/{len(test)} = {(exact + close) / len(test) * 100:.1f}%")

    print("Training the final model on all trusted pairs...")
    t0 = time.time()
    model = Model.train(pairs, iters=args.iters)
    print(f"trained in {time.time() - t0:.1f}s, vocabulary of {len(model.vocab)} Lisan letters")
    model.save(OUT_PATH)
    print(f"saved to {OUT_PATH}")


if __name__ == "__main__":
    main()
