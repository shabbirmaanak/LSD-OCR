"""
Database layer for the LSD-OCR community correction loop.
Uses a dedicated Turso (libSQL) database — separate from any other project's database.
Stores user-submitted correction suggestions and the admin-approved rules that
grow out of them, plus handwriting samples (image + corrected transcription)
collected to eventually fine-tune a handwriting OCR model. No AI involved:
this is plain CRUD plus a cached merge into the deterministic rule tables
in converter_engine.py.
"""

import os
import time
from typing import Any, Dict, List, Optional

TURSO_DATABASE_URL = os.environ.get("TURSO_DATABASE_URL", "")
TURSO_AUTH_TOKEN = os.environ.get("TURSO_AUTH_TOKEN", "")

_client = None


def _get_client():
    """Lazily creates the libsql client. Returns None if not configured."""
    global _client
    if _client is not None:
        return _client
    if not TURSO_DATABASE_URL:
        return None
    try:
        import libsql_client
        _client = libsql_client.create_client_sync(
            url=TURSO_DATABASE_URL,
            auth_token=TURSO_AUTH_TOKEN or None,
        )
        return _client
    except Exception as e:
        print(f"Turso client init failed: {e}")
        return None


def init_schema() -> bool:
    """Creates the suggestions and approved_rules tables if they don't exist."""
    client = _get_client()
    if client is None:
        return False
    client.execute("""
        CREATE TABLE IF NOT EXISTS suggestions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            original_snippet TEXT NOT NULL,
            corrected_snippet TEXT NOT NULL,
            context TEXT,
            preset TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            submitted_at TEXT NOT NULL,
            reviewed_at TEXT,
            reviewer_note TEXT
        )
    """)
    client.execute("""
        CREATE TABLE IF NOT EXISTS approved_rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_pattern TEXT NOT NULL,
            target_pattern TEXT NOT NULL,
            preset TEXT NOT NULL DEFAULT 'alkanz_normal',
            added_at TEXT NOT NULL,
            source_suggestion_id INTEGER,
            UNIQUE(source_pattern, preset)
        )
    """)
    client.execute("""
        CREATE TABLE IF NOT EXISTS handwriting_samples (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            image_blob BLOB NOT NULL,
            image_mime TEXT NOT NULL,
            transcription TEXT NOT NULL,
            context TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            submitted_at TEXT NOT NULL,
            reviewed_at TEXT,
            reviewer_note TEXT
        )
    """)
    return True


def add_suggestion(original_snippet: str, corrected_snippet: str, context: str = "", preset: str = "alkanz_normal") -> Optional[int]:
    client = _get_client()
    if client is None:
        return None
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    rs = client.execute(
        "INSERT INTO suggestions (original_snippet, corrected_snippet, context, preset, status, submitted_at) "
        "VALUES (?, ?, ?, ?, 'pending', ?) RETURNING id",
        [original_snippet, corrected_snippet, context, preset, now],
    )
    try:
        return rs.rows[0][0]
    except Exception:
        return None


def list_suggestions(status: Optional[str] = None) -> List[Dict[str, Any]]:
    client = _get_client()
    if client is None:
        return []
    if status:
        rs = client.execute(
            "SELECT id, original_snippet, corrected_snippet, context, preset, status, submitted_at, reviewed_at, reviewer_note "
            "FROM suggestions WHERE status = ? ORDER BY submitted_at DESC",
            [status],
        )
    else:
        rs = client.execute(
            "SELECT id, original_snippet, corrected_snippet, context, preset, status, submitted_at, reviewed_at, reviewer_note "
            "FROM suggestions ORDER BY submitted_at DESC"
        )
    cols = ["id", "original_snippet", "corrected_snippet", "context", "preset", "status", "submitted_at", "reviewed_at", "reviewer_note"]
    return [dict(zip(cols, row)) for row in rs.rows]


def get_suggestion(suggestion_id: int) -> Optional[Dict[str, Any]]:
    client = _get_client()
    if client is None:
        return None
    rs = client.execute(
        "SELECT id, original_snippet, corrected_snippet, context, preset, status FROM suggestions WHERE id = ?",
        [suggestion_id],
    )
    if not rs.rows:
        return None
    cols = ["id", "original_snippet", "corrected_snippet", "context", "preset", "status"]
    return dict(zip(cols, rs.rows[0]))


def review_suggestion(suggestion_id: int, approve: bool, reviewer_note: str = "") -> bool:
    """Marks a suggestion approved/rejected. If approved, also upserts into approved_rules."""
    client = _get_client()
    if client is None:
        return False

    suggestion = get_suggestion(suggestion_id)
    if suggestion is None:
        return False

    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    new_status = "approved" if approve else "rejected"
    client.execute(
        "UPDATE suggestions SET status = ?, reviewed_at = ?, reviewer_note = ? WHERE id = ?",
        [new_status, now, reviewer_note, suggestion_id],
    )

    if approve:
        client.execute(
            "INSERT INTO approved_rules (source_pattern, target_pattern, preset, added_at, source_suggestion_id) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(source_pattern, preset) DO UPDATE SET target_pattern = excluded.target_pattern, added_at = excluded.added_at",
            [suggestion["original_snippet"], suggestion["corrected_snippet"], suggestion["preset"] or "alkanz_normal", now, suggestion_id],
        )
        _invalidate_rules_cache()

    return True


_rules_cache: Dict[str, Any] = {"data": {}, "fetched_at": 0.0}
_RULES_CACHE_TTL_SECONDS = 30


def _invalidate_rules_cache() -> None:
    _rules_cache["fetched_at"] = 0.0


def get_approved_rules(preset: str) -> Dict[str, str]:
    """Returns approved community rules for a preset, cached briefly to avoid a DB hit per conversion request."""
    now = time.time()
    if now - _rules_cache["fetched_at"] < _RULES_CACHE_TTL_SECONDS and preset in _rules_cache["data"]:
        return _rules_cache["data"][preset]

    client = _get_client()
    if client is None:
        return {}

    try:
        rs = client.execute(
            "SELECT source_pattern, target_pattern FROM approved_rules WHERE preset = ?",
            [preset],
        )
        rules = {row[0]: row[1] for row in rs.rows}
    except Exception as e:
        print(f"Error loading approved rules: {e}")
        rules = {}

    _rules_cache["data"][preset] = rules
    _rules_cache["fetched_at"] = now
    return rules


def add_handwriting_sample(image_bytes: bytes, image_mime: str, transcription: str, context: str = "") -> Optional[int]:
    client = _get_client()
    if client is None:
        return None
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    rs = client.execute(
        "INSERT INTO handwriting_samples (image_blob, image_mime, transcription, context, status, submitted_at) "
        "VALUES (?, ?, ?, ?, 'pending', ?) RETURNING id",
        [image_bytes, image_mime, transcription, context, now],
    )
    try:
        return rs.rows[0][0]
    except Exception:
        return None


def list_handwriting_samples(status: Optional[str] = None) -> List[Dict[str, Any]]:
    """Metadata only (no image_blob, to keep list responses light)."""
    client = _get_client()
    if client is None:
        return []
    if status:
        rs = client.execute(
            "SELECT id, image_mime, transcription, context, status, submitted_at, reviewed_at, reviewer_note "
            "FROM handwriting_samples WHERE status = ? ORDER BY submitted_at DESC",
            [status],
        )
    else:
        rs = client.execute(
            "SELECT id, image_mime, transcription, context, status, submitted_at, reviewed_at, reviewer_note "
            "FROM handwriting_samples ORDER BY submitted_at DESC"
        )
    cols = ["id", "image_mime", "transcription", "context", "status", "submitted_at", "reviewed_at", "reviewer_note"]
    return [dict(zip(cols, row)) for row in rs.rows]


def get_handwriting_sample_image(sample_id: int) -> Optional[Dict[str, Any]]:
    client = _get_client()
    if client is None:
        return None
    rs = client.execute(
        "SELECT image_blob, image_mime FROM handwriting_samples WHERE id = ?",
        [sample_id],
    )
    if not rs.rows:
        return None
    return {"image_blob": rs.rows[0][0], "image_mime": rs.rows[0][1]}


def review_handwriting_sample(sample_id: int, approve: bool, reviewer_note: str = "") -> bool:
    client = _get_client()
    if client is None:
        return False
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    new_status = "approved" if approve else "rejected"
    client.execute(
        "UPDATE handwriting_samples SET status = ?, reviewed_at = ?, reviewer_note = ? WHERE id = ?",
        [new_status, now, reviewer_note, sample_id],
    )
    return True


def is_configured() -> bool:
    return bool(TURSO_DATABASE_URL)
