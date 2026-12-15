"""
One-off production migration: widens approved_rules' uniqueness constraint
from UNIQUE(source_pattern, preset) to UNIQUE(source_pattern, target_pattern, preset),
so more than one genuinely distinct Lisan word (or Roman spelling, in reverse)
can share a Roman-spelling "slot" instead of the first one silently winning.

Rebuilds the table (SQLite/libSQL can't ALTER a UNIQUE constraint in place),
verifies the row count matches exactly before swapping, and leaves the old
table around as approved_rules_old_unique_migration - a safety net, not
auto-dropped by this script.

Run once, by hand: python3 -m scripts.migrate_approved_rules_unique
"""
from backend import db


def main():
    client = db._get_client()
    if client is None:
        print("No Turso client configured (TURSO_DATABASE_URL unset) - aborting.")
        return

    before = client.execute("SELECT COUNT(*) FROM approved_rules").rows[0][0]
    print(f"approved_rules currently has {before} rows.")

    existing = client.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='approved_rules_old_unique_migration'"
    ).rows
    if existing:
        print("approved_rules_old_unique_migration already exists from a previous run - aborting "
              "so nothing gets overwritten. Inspect/drop it by hand first if this is a re-run.")
        return

    print("Creating approved_rules_new with the widened UNIQUE constraint...")
    client.execute("""
        CREATE TABLE approved_rules_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_pattern TEXT NOT NULL,
            target_pattern TEXT NOT NULL,
            preset TEXT NOT NULL DEFAULT 'alkanz_normal',
            added_at TEXT NOT NULL,
            source_suggestion_id INTEGER,
            trust_level TEXT NOT NULL DEFAULT 'reviewed',
            UNIQUE(source_pattern, target_pattern, preset)
        )
    """)

    print("Copying rows across...")
    client.execute("""
        INSERT INTO approved_rules_new
            (source_pattern, target_pattern, preset, added_at, source_suggestion_id, trust_level)
        SELECT source_pattern, target_pattern, preset, added_at, source_suggestion_id, trust_level
        FROM approved_rules
    """)

    after = client.execute("SELECT COUNT(*) FROM approved_rules_new").rows[0][0]
    print(f"approved_rules_new now has {after} rows.")

    if after != before:
        client.execute("DROP TABLE approved_rules_new")
        print(f"MISMATCH ({before} -> {after}) - dropped approved_rules_new, left approved_rules untouched. Aborting.")
        return

    print("Row counts match. Swapping tables...")
    client.execute("ALTER TABLE approved_rules RENAME TO approved_rules_old_unique_migration")
    client.execute("ALTER TABLE approved_rules_new RENAME TO approved_rules")

    final = client.execute("SELECT COUNT(*) FROM approved_rules").rows[0][0]
    print(f"Done. approved_rules now has {final} rows under the new constraint. "
          f"Old table kept as approved_rules_old_unique_migration for safety - drop it by hand once verified.")


if __name__ == "__main__":
    main()
