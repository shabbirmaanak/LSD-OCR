"""
FastAPI Application Backend for Lisan al Dawat (Alkanz / Kanzmarjan / Unicode) Non-AI Document Converter.
"""

import os
import io
import json
import base64
import asyncio
import hashlib
import hmac
import re
import time
import uuid
import requests
from typing import List, Optional, Dict, Any
from fastapi import FastAPI, File, UploadFile, Form, HTTPException, Response, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from backend.converter_engine import convert_text, PRESETS, ALKANZ_NORMAL_RULES
from backend.docx_generator import generate_lsd_docx, generate_lsd_docx_structured
from backend import font_embedder
from backend.doc_parser import extract_text_from_file, extract_structured_pdf, pdf_looks_scanned
from backend.legacy_font_decoder import strip_low_confidence_markers, decode_pdf_with_legacy_fonts
from backend.awraq_engine import generate_awraq_sets, MIN_PAGES_PER_SET, MAX_PAGES_PER_SET
from backend.paginator import add_page_numbers_any, SUPPORTED_EXTENSIONS as PAGINATOR_EXTENSIONS
from backend import db
from backend import geoip
from backend import phonetic_engine

app = FastAPI(
    title="Lisan al Dawat Alkanz Unicode Document Converter",
    description="Non-AI Deterministic Converter for Alkanz, Kanzmarjan, and Unicode Lisan al Dawat documents.",
    version="2.0.0"
)

ADMIN_EMAIL = os.environ.get("LSD_ADMIN_EMAIL", "").strip().lower()
ADMIN_PASSWORD_HASH = os.environ.get("LSD_ADMIN_PASSWORD_HASH", "")
ADMIN_SESSION_SECRET = os.environ.get("LSD_ADMIN_SESSION_SECRET", "")
SESSION_LIFETIME_SECONDS = 30 * 24 * 60 * 60  # 30 days


@app.on_event("startup")
async def on_startup():
    try:
        db.init_schema()
    except Exception as e:
        print(f"DB schema init skipped/failed: {e}")
    try:
        phonetic_engine.preload()
    except Exception as e:
        print(f"Phonetic dictionary preload skipped/failed: {e}")


def hash_password(password: str, salt: Optional[bytes] = None) -> str:
    """PBKDF2-HMAC-SHA256, stdlib only (no bcrypt/argon2 dependency needed)."""
    if salt is None:
        salt = os.urandom(16)
    iterations = 260_000
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iterations_s, salt_b64, digest_b64 = stored_hash.split("$")
        if algo != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations_s))
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def issue_session_token() -> str:
    expiry = int(time.time()) + SESSION_LIFETIME_SECONDS
    payload = str(expiry)
    sig = hmac.new(ADMIN_SESSION_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_session_token(token: str) -> bool:
    try:
        payload, sig = token.split(".", 1)
        expected_sig = hmac.new(ADMIN_SESSION_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return False
        return int(payload) > int(time.time())
    except Exception:
        return False


def require_admin(request_token: Optional[str]):
    if not ADMIN_EMAIL or not ADMIN_PASSWORD_HASH or not ADMIN_SESSION_SECRET:
        raise HTTPException(status_code=503, detail="Admin login is not configured on this server.")
    if not request_token or not verify_session_token(request_token):
        raise HTTPException(status_code=401, detail="Please log in again.")


USAGE_SALT = os.environ.get("LSD_USAGE_SALT", "lsd-ocr-usage-salt-v1")


def _client_ip(request: Optional[Request]) -> str:
    if request is None:
        return ""
    try:
        forwarded = request.headers.get("x-forwarded-for", "")
        ip = forwarded.split(",")[0].strip() if forwarded else ""
        if not ip and request.client:
            ip = request.client.host or ""
        return ip
    except Exception:
        return ""


_ANON_ID_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")


def _anon_client_id(request: Optional[Request]) -> str:
    """The browser-generated, localStorage-persisted anonymous ID sent by
    frontend/js/anon-id.js, if any (older cached pages, API-only callers,
    and browsers with JS/storage disabled never send one)."""
    if request is None:
        return ""
    try:
        raw = (request.headers.get("x-anon-id", "") or "").strip()
    except Exception:
        return ""
    return raw if _ANON_ID_RE.match(raw) else ""


def _user_hash(request: Optional[Request]) -> str:
    """A salted, one-way hash identifying the caller, used only to estimate
    how many distinct people used a tool -- never the raw IP or anonymous ID
    itself. Prefers the client's persisted anonymous ID over its IP address:
    a phone's IP on mobile data is reassigned by the carrier far more often
    than a real visitor actually changes, which otherwise inflates "distinct
    people" by counting the same person's phone as many different people."""
    anon_id = _anon_client_id(request)
    if anon_id:
        try:
            return hmac.new(USAGE_SALT.encode("utf-8"), f"anon:{anon_id}".encode("utf-8"), hashlib.sha256).hexdigest()[:16]
        except Exception:
            pass
    ip = _client_ip(request)
    if not ip:
        return ""
    try:
        return hmac.new(USAGE_SALT.encode("utf-8"), ip.encode("utf-8"), hashlib.sha256).hexdigest()[:16]
    except Exception:
        return ""


def _device_hash(request: Optional[Request]) -> str:
    """Salted hash of the request's persisted anon_id only -- never a
    fallback to the IP. This is deliberately the device-identity half of
    _user_hash: for a browser that sends an anon_id it's the exact same
    value that ends up in usage_events.user_hash for that browser, so a
    registered admin device matches only that specific browser's own rows
    -- never anyone else's device on the same Wi-Fi/router, which is the
    whole point of keying on the device instead of the network."""
    anon_id = _anon_client_id(request)
    if not anon_id:
        return ""
    try:
        return hmac.new(USAGE_SALT.encode("utf-8"), f"anon:{anon_id}".encode("utf-8"), hashlib.sha256).hexdigest()[:16]
    except Exception:
        return ""


_ADMIN_DEVICE_CACHE: Dict[str, Any] = {"hashes": set(), "loaded_at": 0.0}
_ADMIN_DEVICE_CACHE_TTL_SECS = 10.0


def _is_admin_device(request: Optional[Request]) -> bool:
    """Whether this request's browser matches one of the site owner's own
    registered devices (see /api/admin/admin-devices). Cached in-process for
    a few seconds so logging a usage event almost never costs an extra DB
    round trip. A request with no anon_id (storage disabled, an API-only
    caller) can never match -- there's nothing to identify it by, so it's
    simply never counted as admin, which is the safe default.

    loaded_at only advances on a *successful* refresh: confirmed in
    production that stamping it unconditionally (the previous behaviour)
    let a transient DB hiccup silently leave the cache empty or stale for
    the whole TTL window, which was enough for a handful of a just-registered
    device's own events to slip through uncounted as admin in the middle of
    a rapid burst. On failure this keeps the old cache and retries on the
    very next call instead of waiting out the TTL blind."""
    now = time.monotonic()
    if now - _ADMIN_DEVICE_CACHE["loaded_at"] > _ADMIN_DEVICE_CACHE_TTL_SECS:
        try:
            _ADMIN_DEVICE_CACHE["hashes"] = db.get_admin_device_hashes()
            _ADMIN_DEVICE_CACHE["loaded_at"] = now
        except Exception:
            pass
    device_hash = _device_hash(request)
    return bool(device_hash) and device_hash in _ADMIN_DEVICE_CACHE["hashes"]


def _geo_kwargs(request: Optional[Request]) -> Dict[str, str]:
    """Country/continent kwargs for db.log_usage(), resolved from a small
    offline IP-range table bundled in the repo -- no raw IP is stored, and
    no third-party geolocation service is ever called."""
    ip = _client_ip(request)
    if not ip:
        return {"country": "", "country_name": "", "continent": ""}
    try:
        result = geoip.lookup(ip)
    except Exception:
        result = None
    if not result:
        return {"country": "", "country_name": "", "continent": ""}
    code, name, continent = result
    return {"country": code, "country_name": name, "continent": continent}


def get_merged_rules(preset_key: str) -> Dict[str, str]:
    """Base preset rules + any admin-approved community corrections for that preset."""
    preset_val = PRESETS.get(preset_key)
    base_rules = dict(preset_val["rules"]) if preset_val else dict(ALKANZ_NORMAL_RULES)
    try:
        community_rules = db.get_approved_rules(preset_key)
    except Exception as e:
        print(f"Error fetching community rules: {e}")
        community_rules = {}
    base_rules.update(community_rules)
    return base_rules

# Enable CORS for web frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ConvertTextRequest(BaseModel):
    text: str
    preset: Optional[str] = "alkanz_normal"
    custom_rules: Optional[Dict[str, str]] = None


class ExportDocxRequest(BaseModel):
    title: Optional[str] = "Lisan al Dawat Document"
    text: str
    font_name: str = "Amiri"
    font_size: int = 14


class ExportDocxLayoutRequest(BaseModel):
    title: Optional[str] = "Lisan al Dawat Document"
    layout_blocks: List[List[Dict[str, Any]]]
    font_name: str = "Amiri"
    font_size: int = 14


@app.get("/api/presets")
async def get_presets():
    """Returns available keyboard conversion presets and default mapping rules."""
    return JSONResponse(content={
        "success": True,
        "presets": PRESETS,
        "default_preset": "alkanz_normal"
    })


class SuggestionRequest(BaseModel):
    original_snippet: str
    corrected_snippet: str
    context: Optional[str] = ""
    preset: Optional[str] = "alkanz_normal"


class InternalLogUsageRequest(BaseModel):
    tool: str
    bytes_in: Optional[int] = 0
    units: Optional[int] = 0
    unit_label: Optional[str] = ""


# Tools allowed to log usage through this endpoint: "lisanly" runs as a separate
# Node.js function (api/lisanly-check.cjs) with no access to db.log_usage
# directly; "lisanly_extension"/"lisanly_keyboard" are the download-button clicks
# on lisanly.html, logged straight from the browser since there's no other
# server-side moment to count a static-file download from. Fixed allowlist so
# this generic endpoint can't be used to pad another tool's stats.
_INTERNAL_LOG_USAGE_TOOLS = {"lisanly", "lisanly_extension", "lisanly_keyboard"}


@app.post("/api/internal/log-usage")
async def internal_log_usage(req: InternalLogUsageRequest, request: Request):
    """Records usage into the same admin-visible usage_events table every other
    tool uses, for callers that can't call db.log_usage directly: the Lisanly
    Node function (a separate runtime) and the browser itself (for download-button
    clicks, where there's no server-side request to hook into). Forwards/uses the
    real end-user request so _user_hash/_geo_kwargs resolve the actual visitor."""
    if req.tool not in _INTERNAL_LOG_USAGE_TOOLS:
        raise HTTPException(status_code=400, detail="Unknown tool for usage logging.")
    db.log_usage(
        req.tool, bytes_in=req.bytes_in or 0, units=req.units or 0, unit_label=req.unit_label or "",
        user_hash=_user_hash(request), is_admin=_is_admin_device(request), **_geo_kwargs(request),
    )
    return JSONResponse(content={"success": True})


class FeedbackRequest(BaseModel):
    tool: str
    message: str
    contact: Optional[str] = ""


class FeedbackStatusRequest(BaseModel):
    status: str


FEEDBACK_TOOL_LABELS = {
    "awraq": "Awraq Booklet Converter",
    "converter": "Document & OCR Converter",
    "pagination": "Insert Page Numbers",
    "doubletap": "Double-Tap Letter Fix",
    "office": "PDF & Office Converter (coming soon)",
    "phonetic": "Phonetic Typing",
    "lisanly": "Lisanly (external tool)",
    "general": "General feedback / whole website",
    "new_idea": "A new tool idea",
}

FEEDBACK_STATUSES = {"new", "read", "archived"}


class ReviewRequest(BaseModel):
    approve: bool
    note: Optional[str] = ""


class EditSuggestionRequest(BaseModel):
    original_snippet: Optional[str] = None
    corrected_snippet: Optional[str] = None


class AdminLoginRequest(BaseModel):
    email: str
    password: str


@app.post("/api/admin/login")
async def admin_login(req: AdminLoginRequest):
    if not ADMIN_EMAIL or not ADMIN_PASSWORD_HASH or not ADMIN_SESSION_SECRET:
        raise HTTPException(status_code=503, detail="Admin login is not configured on this server.")
    email_ok = hmac.compare_digest(req.email.strip().lower(), ADMIN_EMAIL)
    password_ok = verify_password(req.password, ADMIN_PASSWORD_HASH)
    if not (email_ok and password_ok):
        raise HTTPException(status_code=401, detail="Incorrect email or password.")
    return JSONResponse(content={"success": True, "token": issue_session_token()})


AUTO_LIVE_PRESETS = {"phonetic_dictionary"}


@app.get("/api/rules/community")
async def get_community_rules(preset: str = "alkanz_normal"):
    """Returns community correction rules for a preset, for the client to merge in.
    For presets in AUTO_LIVE_PRESETS, also returns which of those entries are still
    at 'community' trust (live immediately on submission, not yet admin-reviewed),
    so the client can mark them differently from the fully-trusted dictionary."""
    try:
        rules = db.get_approved_rules(preset)
        unreviewed = db.get_unreviewed_rule_sources(preset) if preset in AUTO_LIVE_PRESETS else []
    except Exception as e:
        print(f"Error fetching community rules: {e}")
        rules = {}
        unreviewed = []
    return JSONResponse(content={"success": True, "preset": preset, "rules": rules, "unreviewed": unreviewed})


@app.post("/api/suggestions")
async def submit_suggestion(req: SuggestionRequest):
    """Public endpoint: anyone can submit a correction suggestion. For most presets this
    only takes effect once an admin reviews it. For AUTO_LIVE_PRESETS (currently just the
    phonetic dictionary - low risk, high volume, and waiting for review would make the
    feature useless) it also goes live immediately at 'community' trust, still logged
    here for admin review/revert later."""
    if not req.original_snippet.strip() or not req.corrected_snippet.strip():
        raise HTTPException(status_code=400, detail="Both original and corrected text are required.")
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Suggestion storage is not configured on this server yet.")

    original = req.original_snippet.strip()
    corrected = req.corrected_snippet.strip()
    preset = req.preset or "alkanz_normal"

    suggestion_id = db.add_suggestion(
        original_snippet=original,
        corrected_snippet=corrected,
        context=(req.context or "").strip(),
        preset=preset,
    )
    if suggestion_id is None:
        raise HTTPException(status_code=500, detail="Could not save suggestion.")

    if preset in AUTO_LIVE_PRESETS:
        if preset == "phonetic_dictionary":
            # Phonetic words are stored as two rows - a forward lookup (normalized
            # English key -> LSD word) and a reverse lookup (LSD word -> canonical
            # English spelling) - so both typing directions work immediately.
            key = phonetic_engine.normalize_key(original)
            db.auto_insert_community_rule(key, corrected, "phonetic_forward", suggestion_id)
            db.auto_insert_community_rule(corrected, original, "phonetic_reverse", suggestion_id)
        else:
            db.auto_insert_community_rule(original, corrected, preset, suggestion_id)

    return JSONResponse(content={"success": True, "id": suggestion_id})


class PhoneticConvertRequest(BaseModel):
    text: str
    direction: Optional[str] = "forward"


@app.post("/api/phonetic/convert")
async def phonetic_convert(req: PhoneticConvertRequest, request: Request):
    """Server-side phonetic transliteration: the dictionary (base + community)
    lives only in Turso, never sent to the browser. The client sends what's being
    typed and gets back only the converted result."""
    if len(req.text) > 20000:
        raise HTTPException(status_code=400, detail="Text is too long.")
    if req.direction == "reverse":
        result = phonetic_engine.convert_text_reverse(req.text)
    else:
        result = phonetic_engine.convert_text(req.text)
    word_count = len(req.text.split())
    db.log_usage(
        "phonetic", bytes_in=len(req.text.encode("utf-8")), units=word_count, unit_label="words",
        user_hash=_user_hash(request), is_admin=_is_admin_device(request), **_geo_kwargs(request),
    )
    return JSONResponse(content={"success": True, "html": result["html"], "plainText": result["plainText"]})


@app.get("/api/admin/suggestions")
async def admin_list_suggestions(status: Optional[str] = None, x_admin_token: Optional[str] = Header(default=None)):
    require_admin(x_admin_token)
    return JSONResponse(content={"success": True, "suggestions": db.list_suggestions(status)})


TOOL_DISPLAY_NAMES = {
    "converter": "Document & OCR Converter",
    "doubletap": "Double-Tap Letter Fix",
    "awraq": "Awraq Booklet Converter",
    "pagination": "Insert Page Numbers",
    "office": "PDF & Office Converter",
    "phonetic": "Phonetic Typing",
    "lisanly": "Lisanly (Spell Checker)",
    "lisanly_extension": "Lisanly Browser Extension (downloads)",
    "lisanly_keyboard": "Lisanly Android Keyboard (downloads)",
}


@app.get("/api/admin/usage-summary")
async def admin_usage_summary(x_admin_token: Optional[str] = Header(default=None)):
    require_admin(x_admin_token)
    rows = db.get_usage_summary()
    sessions = db.get_usage_sessions()
    for row in rows:
        row["display_name"] = TOOL_DISPLAY_NAMES.get(row["tool"], row["tool"])
        row["sessions"] = sessions.get(row["tool"], 0)
    return JSONResponse(content={"success": True, "tools": rows})


@app.get("/api/admin/blob-health")
async def admin_blob_health(x_admin_token: Optional[str] = Header(default=None)):
    """Whether the Blob storage cleanup sweep (daily Cron + manual
    /api/awraq/cleanup calls) is actually still running, and what the store
    currently holds -- so a runaway store (e.g. the ~450MB of orphaned
    uploads found and swept on 2026-12-26) shows up here on its own instead
    of needing someone to notice a Vercel billing alert first."""
    require_admin(x_admin_token)
    latest = db.get_latest_blob_cleanup()
    if not latest:
        return JSONResponse(content={"success": True, "latest": None, "stale": True})
    from datetime import datetime, timezone
    ran_at = datetime.strptime(latest["ran_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    hours_since = (datetime.now(timezone.utc) - ran_at).total_seconds() / 3600
    # The Cron runs daily; two missed days in a row (not one slow/delayed
    # run) is what should actually raise an eyebrow.
    latest["stale"] = hours_since > 50
    latest["hours_since"] = round(hours_since, 1)
    return JSONResponse(content={"success": True, "latest": latest})


@app.get("/api/admin/usage-geo")
async def admin_usage_geo(x_admin_token: Optional[str] = Header(default=None)):
    require_admin(x_admin_token)
    countries = db.get_usage_by_country()
    continents = db.get_usage_by_continent()
    top_tools = db.get_top_tool_by_region()
    for row in countries:
        top = top_tools["countries"].get(row["country"])
        if top:
            row["top_tool"] = top["tool"]
            row["top_tool_display"] = TOOL_DISPLAY_NAMES.get(top["tool"], top["tool"])
            row["top_tool_pct"] = top["pct"]
    for row in continents:
        top = top_tools["continents"].get(row["continent"])
        if top:
            row["top_tool"] = top["tool"]
            row["top_tool_display"] = TOOL_DISPLAY_NAMES.get(top["tool"], top["tool"])
            row["top_tool_pct"] = top["pct"]
    return JSONResponse(content={
        "success": True,
        "countries": countries,
        "continents": continents,
    })


class RegisterAdminDeviceRequest(BaseModel):
    label: str


@app.post("/api/admin/admin-devices")
async def admin_register_admin_device(
    req: RegisterAdminDeviceRequest, request: Request, x_admin_token: Optional[str] = Header(default=None),
):
    """Registers *this browser* (the one this request came from) as one of
    the site owner's own devices, so usage from it stops counting toward
    'distinct people'. Open the admin panel on the phone/laptop you want
    registered and submit this from there -- it keys on that browser's
    persisted anon_id, salted and hashed the same way as every other usage
    record, never on its IP, so a colleague or family member sharing the
    same Wi-Fi is unaffected."""
    require_admin(x_admin_token)
    label = (req.label or "").strip()
    if not label:
        raise HTTPException(status_code=400, detail="Please name this device (e.g. 'My phone', 'Work laptop').")
    if len(label) > 60:
        raise HTTPException(status_code=400, detail="Name is too long (60 characters max).")
    device_hash = _device_hash(request)
    if not device_hash:
        raise HTTPException(status_code=400, detail="Could not identify this browser. Make sure cookies/storage aren't blocked, then reload and try again.")
    if not db.register_admin_device(device_hash, label):
        raise HTTPException(status_code=500, detail="Could not save this device.")
    _ADMIN_DEVICE_CACHE["loaded_at"] = 0.0  # force an immediate refresh, not a stale minute-old one
    return JSONResponse(content={"success": True})


@app.get("/api/admin/admin-devices")
async def admin_list_admin_devices(x_admin_token: Optional[str] = Header(default=None)):
    require_admin(x_admin_token)
    return JSONResponse(content={"success": True, "devices": db.list_admin_devices()})


@app.delete("/api/admin/admin-devices/{device_hash}")
async def admin_remove_admin_device(device_hash: str, x_admin_token: Optional[str] = Header(default=None)):
    require_admin(x_admin_token)
    if not db.remove_admin_device(device_hash):
        raise HTTPException(status_code=500, detail="Could not remove this device. Please try again.")
    _ADMIN_DEVICE_CACHE["loaded_at"] = 0.0
    return JSONResponse(content={"success": True})


@app.post("/api/feedback")
async def submit_feedback(req: FeedbackRequest):
    """Public endpoint: anyone can leave an idea/opinion about an existing or upcoming tool."""
    if req.tool not in FEEDBACK_TOOL_LABELS:
        raise HTTPException(status_code=400, detail="Please choose which tool this feedback is about.")
    message = req.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="Please write your feedback before sending.")
    if len(message) > 4000:
        raise HTTPException(status_code=400, detail="Feedback is too long (4000 characters max).")
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Feedback storage is not configured on this server yet.")

    feedback_id = db.add_feedback(tool=req.tool, message=message, contact=(req.contact or "").strip())
    if feedback_id is None:
        raise HTTPException(status_code=500, detail="Could not save feedback.")
    return JSONResponse(content={"success": True, "id": feedback_id})


@app.get("/api/admin/feedback")
async def admin_list_feedback(status: Optional[str] = None, x_admin_token: Optional[str] = Header(default=None)):
    require_admin(x_admin_token)
    rows = db.list_feedback(status)
    for row in rows:
        row["tool_label"] = FEEDBACK_TOOL_LABELS.get(row["tool"], row["tool"])
    return JSONResponse(content={"success": True, "feedback": rows})


@app.post("/api/admin/feedback/{feedback_id}/status")
async def admin_update_feedback_status(feedback_id: int, req: FeedbackStatusRequest, x_admin_token: Optional[str] = Header(default=None)):
    require_admin(x_admin_token)
    if req.status not in FEEDBACK_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid status.")
    ok = db.update_feedback_status(feedback_id, req.status)
    if not ok:
        raise HTTPException(status_code=404, detail="Feedback not found or could not be updated.")
    return JSONResponse(content={"success": True})


@app.post("/api/admin/suggestions/{suggestion_id}/review")
async def admin_review_suggestion(suggestion_id: int, req: ReviewRequest, x_admin_token: Optional[str] = Header(default=None)):
    require_admin(x_admin_token)
    ok = db.review_suggestion(suggestion_id, approve=req.approve, reviewer_note=req.note or "")
    if not ok:
        raise HTTPException(status_code=404, detail="Suggestion not found or could not be updated.")
    return JSONResponse(content={"success": True})


@app.patch("/api/admin/suggestions/{suggestion_id}")
async def admin_edit_suggestion(suggestion_id: int, req: EditSuggestionRequest, x_admin_token: Optional[str] = Header(default=None)):
    require_admin(x_admin_token)
    ok = db.update_suggestion(suggestion_id, original_snippet=req.original_snippet, corrected_snippet=req.corrected_snippet)
    if not ok:
        raise HTTPException(status_code=404, detail="Suggestion not found, already reviewed, or nothing to update.")
    return JSONResponse(content={"success": True})


MAX_HANDWRITING_DIMENSION = 2200


def _compress_image_for_storage(content: bytes) -> tuple:
    """Downscales/re-encodes an uploaded photo to a reasonable size for DB storage.
    Returns (bytes, mime_type)."""
    from PIL import Image
    img = Image.open(io.BytesIO(content))
    img = img.convert("RGB")
    if max(img.size) > MAX_HANDWRITING_DIMENSION:
        img.thumbnail((MAX_HANDWRITING_DIMENSION, MAX_HANDWRITING_DIMENSION), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue(), "image/jpeg"


@app.post("/api/handwriting-samples")
async def submit_handwriting_sample(
    file: UploadFile = File(...),
    transcription: str = Form(...),
    context: Optional[str] = Form("")
):
    """
    Public endpoint: submit a photo/scan of handwritten Lisan al-Dawat text together
    with its correct transcription. These are queued for admin review and, once
    approved, become training data for a future handwriting-recognition model
    (see scripts/ocr_training/README.md) -- there is no synthetic substitute for
    real handwriting samples.
    """
    if not transcription.strip():
        raise HTTPException(status_code=400, detail="A transcription of the handwriting is required.")
    if not db.is_configured():
        raise HTTPException(status_code=503, detail="Handwriting sample storage is not configured on this server yet.")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Empty file upload.")

    try:
        image_bytes, image_mime = await asyncio.to_thread(_compress_image_for_storage, content)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not read image: {e}")

    sample_id = db.add_handwriting_sample(
        image_bytes=image_bytes,
        image_mime=image_mime,
        transcription=transcription.strip(),
        context=(context or "").strip(),
    )
    if sample_id is None:
        raise HTTPException(status_code=500, detail="Could not save handwriting sample.")
    return JSONResponse(content={"success": True, "id": sample_id})


@app.get("/api/admin/handwriting-samples")
async def admin_list_handwriting_samples(status: Optional[str] = None, x_admin_token: Optional[str] = Header(default=None)):
    require_admin(x_admin_token)
    return JSONResponse(content={"success": True, "samples": db.list_handwriting_samples(status)})


@app.get("/api/admin/handwriting-samples/{sample_id}/image")
async def admin_get_handwriting_sample_image(
    sample_id: int,
    x_admin_token: Optional[str] = Header(default=None),
    token: Optional[str] = None
):
    # <img> tags can't send a custom header, so this endpoint also accepts
    # the admin token as a query param.
    require_admin(x_admin_token or token)
    row = db.get_handwriting_sample_image(sample_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Sample not found.")
    return Response(content=row["image_blob"], media_type=row["image_mime"])


@app.post("/api/admin/handwriting-samples/{sample_id}/review")
async def admin_review_handwriting_sample(sample_id: int, req: ReviewRequest, x_admin_token: Optional[str] = Header(default=None)):
    require_admin(x_admin_token)
    ok = db.review_handwriting_sample(sample_id, approve=req.approve, reviewer_note=req.note or "")
    if not ok:
        raise HTTPException(status_code=404, detail="Sample not found or could not be updated.")
    return JSONResponse(content={"success": True})


@app.post("/api/convert")
async def convert_document(
    request: Request,
    file: Optional[UploadFile] = File(None),
    text: Optional[str] = Form(None),
    preset: str = Form("alkanz_normal"),
    custom_rules_json: Optional[str] = Form(None),
    blob_url: Optional[str] = Form(None),
    blob_filename: Optional[str] = Form(None)
):
    """
    Deterministically converts uploaded document or text string using specified mapping rules.
    """
    try:
        raw_text = ""
        filename = "pasted_text.txt"
        image_base64 = None
        structured_layout = None
        content = None

        if blob_url:
            # Large files skip the multipart path entirely: the browser
            # uploads them in small pieces to our own domain (see
            # api/chunked-upload.mjs), which reassembles them in Vercel Blob
            # and hands us just the resulting URL to fetch and discard. This
            # store only supports public access (confirmed directly: a
            # private put/get against it 400s with "Cannot use private
            # access on a public store") - the blob's pathname already
            # carries an unguessable per-upload session id, and it's deleted
            # again moments later in the `finally` below.
            filename = blob_filename or blob_url.rsplit('/', 1)[-1]
            from vercel import blob as vercel_blob
            try:
                result = await vercel_blob.get_blob(blob_url, access="public")
                content = result.body
            except Exception as e:
                raise HTTPException(status_code=502, detail=f"Could not retrieve the uploaded file: {e}")
            finally:
                try:
                    await vercel_blob.delete_blob(blob_url)
                except Exception as cleanup_err:
                    print(f"Blob cleanup failed (non-fatal): {cleanup_err}")
        elif file is not None:
            filename = file.filename
            content = await file.read()

        if content:
            ext = filename.lower().split('.')[-1] if '.' in filename else ''

            # Photos/scans currently route to OCR, which has no trained
            # handwriting model at all and whose printed-text accuracy is a
            # known, separate problem (see the scanned-PDF OCR accuracy
            # investigation) - good enough to collect handwriting samples
            # with (see /api/handwriting-samples), not to hand a user back
            # as a finished conversion. Rejecting here, before OCR ever
            # runs, means a bad input gets an honest, specific message
            # instead of a result that looks like the tool itself is broken.
            if ext in ['png', 'jpg', 'jpeg', 'webp', 'bmp', 'tif', 'tiff']:
                raise HTTPException(
                    status_code=400,
                    detail="This converter reads typed PDF and Word documents, not photos or scans - automatic reading of a photo or scan isn't accurate enough yet to give you a real result. If you have the original PDF or Word file, upload that instead."
                )
            if ext == 'pdf' and pdf_looks_scanned(content):
                raise HTTPException(
                    status_code=400,
                    detail="This PDF looks like a scan or photo saved as a PDF rather than a typed document - automatic reading of a scan isn't accurate enough yet to give you a real result. If you have the original Word file, or a PDF that was typed/printed digitally (not scanned), upload that instead."
                )

            raw_text = await asyncio.to_thread(extract_text_from_file, content, filename, True)

            if ext == 'pdf':
                extracted_layout = await asyncio.to_thread(extract_structured_pdf, content)
                if extracted_layout and any(page_lines for page_lines in extracted_layout):
                    structured_layout = extracted_layout
        elif text:
            raw_text = text

        if not raw_text and not image_base64:
            raw_text = ""
            
        # Parse custom rules if provided (the client sends its live-session rule table,
        # which already includes community-approved rules fetched via /api/rules/community).
        # Otherwise fall back to the server-side preset + community merge.
        rules_dict = None
        if custom_rules_json:
            try:
                rules_dict = json.loads(custom_rules_json)
            except Exception:
                rules_dict = None

        if not rules_dict:
            rules_dict = get_merged_rules(preset)

        converted_text, replacements_count = convert_text(
            raw_text,
            rules=rules_dict,
            preset_key=preset
        )

        # raw_text can carry low-confidence sentinel markers (see
        # extract_text_from_file's flag_low_confidence) that convert_text's
        # rule substitutions leave untouched - stripped only now, once
        # convert_text has had its say, so the returned spans land on the
        # actual positions of the text a reader sees, not raw_text's own
        # (different, pre-substitution) positions.
        converted_text, low_confidence_spans = strip_low_confidence_markers(converted_text)
        raw_text, _ = strip_low_confidence_markers(raw_text)

        converted_layout = None
        if structured_layout:
            converted_layout = []
            for page_lines in structured_layout:
                conv_page = []
                for line in page_lines:
                    conv_line_text, _ = convert_text(line["text"], rules=rules_dict, preset_key=preset)
                    conv_page.append({**line, "text": conv_line_text})
                converted_layout.append(conv_page)

        if content or raw_text:
            tool_name = "doubletap" if preset == "doubletap" else "converter"
            bytes_in = len(content) if content else len((text or "").encode("utf-8"))
            line_count = raw_text.count("\n") + 1 if raw_text.strip() else 0
            db.log_usage(tool_name, bytes_in=bytes_in, units=line_count, unit_label="lines", user_hash=_user_hash(request), is_admin=_is_admin_device(request), **_geo_kwargs(request))

        return JSONResponse(content={
            "success": True,
            "filename": filename,
            "original_text": raw_text,
            "converted_text": converted_text,
            "replacements_count": replacements_count,
            "preset_used": preset,
            "image_base64": image_base64,
            "layout_blocks": converted_layout,
            "low_confidence_spans": low_confidence_spans
        })
        
    except HTTPException:
        # An intentional rejection (e.g. the image/scanned-PDF check above)
        # must reach the client with its own status and message, not get
        # caught below and re-wrapped into a 500 with a mangled
        # "<status>: <detail>" string.
        raise
    except Exception as e:
        print(f"Error during conversion: {e}")
        raise HTTPException(status_code=500, detail=str(e))


from urllib.parse import quote

@app.post("/api/export-docx")
async def export_docx(req: ExportDocxRequest):
    """
    Generates downloadable Microsoft Word (.docx) document with native RTL formatting.
    """
    try:
        embeddable = font_embedder.resolve_embeddable_font(req.font_name)
        export_font_name = embeddable[0] if embeddable else req.font_name

        pages_payload = [{
            "page_num": 1,
            "text": req.text,
            "image_bytes": None
        }]

        docx_bytes = generate_lsd_docx(
            pages_data=pages_payload,
            document_title=req.title or "Lisan al Dawat Document",
            include_images=False,
            font_name=export_font_name,
            font_size=req.font_size
        )

        if embeddable:
            family_name, font_path = embeddable
            docx_bytes = font_embedder.embed_font(docx_bytes, family_name, font_path)

        ascii_filename = "LSD_Converted_Document.docx"
        encoded_filename = quote(f"{req.title or 'LSD_Converted_Document'}.docx")
        
        return Response(
            content=docx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={
                "Content-Disposition": f"attachment; filename=\"{ascii_filename}\"; filename*=UTF-8''{encoded_filename}"
            }
        )
    except Exception as e:
        print(f"Error in /api/export-docx: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to generate docx: {str(e)}")


@app.post("/api/export-docx-layout")
async def export_docx_layout(req: ExportDocxLayoutRequest):
    """
    Generates a .docx that preserves the original PDF's layout (relative font
    sizes, bold headings, centering, spacing) as captured at conversion time.
    Independent of any manual edits made afterward in the plain text editor.
    """
    try:
        if not req.layout_blocks or not any(page for page in req.layout_blocks):
            raise HTTPException(status_code=400, detail="No layout data to export. Convert a text-layer PDF first.")

        embeddable = font_embedder.resolve_embeddable_font(req.font_name)
        export_font_name = embeddable[0] if embeddable else req.font_name

        docx_bytes = generate_lsd_docx_structured(
            pages_layout=req.layout_blocks,
            document_title=req.title or "Lisan al Dawat Document",
            font_name=export_font_name,
            base_font_size=req.font_size
        )

        if embeddable:
            family_name, font_path = embeddable
            docx_bytes = font_embedder.embed_font(docx_bytes, family_name, font_path)

        ascii_filename = "LSD_Converted_Document_Layout.docx"
        encoded_filename = quote(f"{req.title or 'LSD_Converted_Document_Layout'}.docx")

        return Response(
            content=docx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={
                "Content-Disposition": f"attachment; filename=\"{ascii_filename}\"; filename*=UTF-8''{encoded_filename}"
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error in /api/export-docx-layout: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to generate layout-preserving docx: {str(e)}")


@app.post("/api/add-page-numbers")
async def add_page_numbers(
    request: Request,
    file: UploadFile = File(...),
    options_json: str = Form(...)
):
    """
    Accepts an uploaded printable document (.docx or an image) without page
    numbers, plus pagination settings from the "Insert Page Numbers"
    dialog, and returns a copy with page numbers applied:
    - .docx -> live Word PAGE/NUMPAGES fields in the header/footer
    - .pdf  -> a single stamp burned onto each page
    - image -> a single stamp (per frame, for multi-page TIFF/GIF)

    PPTX is not supported here -- see backend/paginator.py's module
    docstring for why (Vercel Lambda size limit).
    """
    try:
        filename = file.filename or "document"
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if ext not in PAGINATOR_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file type '.{ext}'. Please upload a .docx, .pdf or image file to paginate."
            )

        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Uploaded document is empty.")

        try:
            options = json.loads(options_json) if options_json else {}
        except Exception:
            options = {}

        result_bytes, media_type = await asyncio.to_thread(add_page_numbers_any, content, filename, options)

        db.log_usage("pagination", bytes_in=len(content), units=1, unit_label="documents", user_hash=_user_hash(request), is_admin=_is_admin_device(request), **_geo_kwargs(request))

        base_name = os.path.splitext(filename)[0]
        ascii_filename = f"Paginated_Document.{ext}"
        encoded_filename = quote(f"{base_name}_paginated.{ext}")

        return Response(
            content=result_bytes,
            media_type=media_type,
            headers={
                "Content-Disposition": f"attachment; filename=\"{ascii_filename}\"; filename*=UTF-8''{encoded_filename}"
            }
        )
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        print(f"Error in /api/add-page-numbers: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to insert page numbers: {str(e)}")


@app.get("/api/fonts")
async def get_fonts():
    """Returns list of uploaded custom preset font files."""
    fonts_dir = os.path.join(os.path.dirname(__file__), "..", "frontend", "fonts")
    fonts_list = []
    if os.path.exists(fonts_dir):
        for fname in os.listdir(fonts_dir):
            if fname.lower().endswith(('.ttf', '.otf', '.woff', '.woff2')):
                name = os.path.splitext(fname)[0].replace('-', ' ').replace('_', ' ')
                fonts_list.append({
                    "font_name": name,
                    "filename": fname,
                    "url": f"/static/fonts/{fname}"
                })
    return JSONResponse(content={"success": True, "fonts": fonts_list})


@app.post("/api/upload-font")
async def upload_font(file: UploadFile = File(...)):
    """Uploads custom font file (.ttf, .otf, .woff) to preset fonts directory."""
    try:
        fonts_dir = os.path.join(os.path.dirname(__file__), "..", "frontend", "fonts")
        os.makedirs(fonts_dir, exist_ok=True)
        
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Uploaded font file is empty.")
            
        save_path = os.path.join(fonts_dir, file.filename)
        with open(save_path, "wb") as f:
            f.write(content)
            
        font_name = os.path.splitext(file.filename)[0].replace('-', ' ').replace('_', ' ')
        
        return JSONResponse(content={
            "success": True,
            "filename": file.filename,
            "font_name": font_name,
            "url": f"/static/fonts/{file.filename}"
        })
    except Exception as e:
        print(f"Error uploading font: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/sample")
async def get_sample():
    """
    Returns sample document text encoded with Alkanz keyboard layout.
    """
    sample_path = os.path.join(os.path.dirname(__file__), "..", "sample_data", "sample_alkanz.txt")
    raw_sample = ""
    if os.path.exists(sample_path):
        with open(sample_path, "r", encoding="utf-8") as f:
            raw_sample = f.read()
            
    converted_sample, count = convert_text(raw_sample, preset_key="alkanz_normal")
    
    return JSONResponse(content={
        "success": True,
        "filename": "sample_alkanz.txt",
        "original_text": raw_sample,
        "converted_text": converted_sample,
        "replacements_count": count
    })


class AwraqConvertRequest(BaseModel):
    blob_url: str
    filename: str = "document.pdf"
    final_size: str = "A5"
    pages_per_set: int = 16
    margin_mm: float = 6.0
    gutter_mm: float = 8.0
    split_sides: bool = False


def _download_blob(blob_url: str) -> bytes:
    resp = requests.get(blob_url, timeout=120)
    resp.raise_for_status()
    return resp.content


BLOB_READ_WRITE_TOKEN = os.environ.get("BLOB_READ_WRITE_TOKEN", "")

try:
    from vercel import blob as vercel_blob
except ImportError:  # pragma: no cover - not installed in local/dev environments
    vercel_blob = None


async def _upload_preview_to_blob(content: bytes, pathname: str, content_type: str = "application/pdf") -> Optional[str]:
    """
    Best-effort upload of generated output to Vercel Blob storage, so the
    frontend can fetch/preview it via a real HTTPS URL instead of getting it
    back in the response body (which, like the request body, Vercel caps at
    4.5MB). Client-side blob:/data: URLs also do not reliably render an
    inline PDF across browsers (notably mobile Chrome aborts the
    navigation). Returns the public URL, or None if unavailable for any
    reason -- callers must fall back to the (always-present) base64 copy, so
    a failure here never blocks the conversion itself from succeeding. These
    are temporary: see _cleanup_old_blobs.
    """
    if not vercel_blob or not BLOB_READ_WRITE_TOKEN:
        return None
    try:
        result = await vercel_blob.put_blob(
            pathname, content, access="public", add_random_suffix=True, content_type=content_type,
        )
        return result.url
    except Exception as e:
        print(f"Awraq: preview upload to Blob failed (falling back to inline PDF): {e}")
        return None


async def _delete_blob_safe(target) -> None:
    """Best-effort blob delete; never raises -- a stray blob just gets swept later."""
    if not vercel_blob or not BLOB_READ_WRITE_TOKEN or not target:
        return
    try:
        await vercel_blob.delete_blob(target)
    except Exception as e:
        print(f"Awraq: blob delete failed (will be swept later): {e}")


async def _cleanup_old_blobs(prefix: str, max_age_hours: float = 1.0) -> int:
    """
    Deletes blobs under `prefix` older than max_age_hours. Run opportunistically
    right after they're created/consumed (so they stay short-lived during real
    use) and once a day via a Vercel Cron as a backstop for quiet periods with
    no traffic. Returns the number deleted.
    """
    if not vercel_blob or not BLOB_READ_WRITE_TOKEN:
        return 0
    from datetime import datetime, timedelta, timezone
    cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
    stale = []
    try:
        async for item in vercel_blob.query_blobs(prefix=prefix):
            uploaded_at = item.uploaded_at
            if uploaded_at.tzinfo is None:
                uploaded_at = uploaded_at.replace(tzinfo=timezone.utc)
            if uploaded_at < cutoff:
                stale.append(item.pathname)
        if stale:
            await vercel_blob.delete_blob(stale)
    except Exception as e:
        print(f"Blob cleanup sweep failed for prefix '{prefix}': {e}")
    return len(stale)


_MANAGED_BLOB_PREFIXES = ("awraq-previews/", "pagination-outputs/")


async def _cleanup_orphaned_uploads(max_age_hours: float = 24.0) -> int:
    """
    Deletes any blob NOT under one of _MANAGED_BLOB_PREFIXES (i.e. not one of
    the short-lived preview/output blobs _cleanup_old_blobs already handles)
    once it's older than max_age_hours.

    These are original documents a browser uploaded straight to Blob for
    Awraq or Pagination (see api/awraq-blob-auth.js, api/pagination-blob-auth.js)
    before handing the resulting URL to the backend to fetch-and-delete. The
    backend does delete them right after a conversion finishes - but if the
    browser never follows through (the tab is closed, the connection drops,
    the request errors before it gets that far), nothing else ever revisits
    that upload, and it sits in the store indefinitely. Found exactly this in
    production via /api/awraq/cleanup?stats=1: several-hundred-MB of such
    uploads, some duplicated, going back further than any reasonable
    in-flight conversion -- plus files left over under converter-uploads/ and
    uploads/ from the Document Converter's old direct-to-Blob upload path
    (superseded by api/chunked-upload.mjs; see the "Previously uploaded
    straight from the browser" comment in frontend/js/app.js), which no
    longer has any code that would ever reference or clean them up.

    24h is deliberately generous: a legitimate upload is read and deleted
    within seconds of the conversion request that follows it, so anything
    still sitting here a day later was abandoned, not merely slow.
    """
    if not vercel_blob or not BLOB_READ_WRITE_TOKEN:
        return 0
    from datetime import datetime, timedelta, timezone
    cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
    stale = []
    try:
        async for item in vercel_blob.query_blobs():
            if item.pathname.startswith(_MANAGED_BLOB_PREFIXES):
                continue
            uploaded_at = item.uploaded_at
            if uploaded_at.tzinfo is None:
                uploaded_at = uploaded_at.replace(tzinfo=timezone.utc)
            if uploaded_at < cutoff:
                stale.append(item.pathname)
        if stale:
            await vercel_blob.delete_blob(stale)
    except Exception as e:
        print(f"Blob cleanup sweep failed for orphaned uploads: {e}")
    return len(stale)


@app.get("/api/awraq/cleanup")
async def awraq_cleanup(stats: bool = False):
    """Deletes stale set-preview PDFs and paginated-document outputs. Called by a daily Vercel Cron as a backstop.

    ?stats=1 is read-only: it does no deleting and instead reports how many
    bytes sit under each top-level path in the whole store (not just the two
    prefixes this cleanup manages), to diagnose Blob storage usage that the
    normal sweep isn't accounting for. No pathnames or content are returned,
    only aggregate counts/bytes per top-level folder.
    """
    if stats:
        if not vercel_blob or not BLOB_READ_WRITE_TOKEN:
            return JSONResponse(content={"success": False, "error": "Blob storage is not configured."})
        totals: Dict[str, Dict[str, int]] = {}
        try:
            async for item in vercel_blob.query_blobs():
                top = item.pathname.split("/", 1)[0]
                bucket = totals.setdefault(top, {"count": 0, "bytes": 0})
                bucket["count"] += 1
                bucket["bytes"] += item.size
        except Exception as e:
            return JSONResponse(content={"success": False, "error": str(e)})
        return JSONResponse(content={"success": True, "by_prefix": totals})

    deleted_previews, deleted_pagination, deleted_orphans = await asyncio.gather(
        _cleanup_old_blobs("awraq-previews/", max_age_hours=1.0),
        _cleanup_old_blobs("pagination-outputs/", max_age_hours=0.25),
        _cleanup_orphaned_uploads(max_age_hours=24.0),
    )

    # Records what the store looks like right after this sweep, so the admin
    # dashboard can show whether the daily Cron is actually still running and
    # how big the store currently is -- without anyone needing to check the
    # Vercel dashboard by hand (see get_latest_blob_cleanup).
    store_bytes = store_count = None
    log_error = None
    if vercel_blob and BLOB_READ_WRITE_TOKEN:
        try:
            store_bytes, store_count = 0, 0
            async for item in vercel_blob.query_blobs():
                store_count += 1
                store_bytes += item.size
        except Exception as e:
            store_bytes = store_count = None
            log_error = str(e)
    db.log_blob_cleanup(
        deleted_previews=deleted_previews, deleted_pagination=deleted_pagination, deleted_orphans=deleted_orphans,
        store_bytes=store_bytes, store_count=store_count, error=log_error,
    )

    return JSONResponse(content={"success": True, "deleted": deleted_previews + deleted_pagination + deleted_orphans})


@app.post("/api/awraq/convert")
async def awraq_convert(payload: AwraqConvertRequest, request: Request):
    """
    Converts a PDF (e.g. a long sermon) already uploaded to Vercel Blob
    storage into RTL saddle-stitch booklet "sets" ready to print
    front-and-back, fold, and staple. The browser uploads the PDF directly
    to Blob storage first (bypassing the serverless function's request
    size limit) and only sends us the resulting blob URL.
    """
    try:
        if not payload.blob_url:
            raise HTTPException(status_code=400, detail="Missing uploaded file reference.")
        if not payload.filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Please upload a PDF file.")

        try:
            content = await asyncio.to_thread(_download_blob, payload.blob_url)
        except requests.RequestException as e:
            raise HTTPException(status_code=400, detail=f"Could not retrieve the uploaded file: {e}")

        if not content:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")

        final_size = payload.final_size
        pages_per_set = payload.pages_per_set
        margin_mm = payload.margin_mm
        gutter_mm = payload.gutter_mm
        split_sides = payload.split_sides

        if pages_per_set % 4 != 0 or not (MIN_PAGES_PER_SET <= pages_per_set <= MAX_PAGES_PER_SET):
            raise HTTPException(
                status_code=400,
                detail=f"pages_per_set must be a multiple of 4 between {MIN_PAGES_PER_SET} and {MAX_PAGES_PER_SET}."
            )

        # The original upload has been read into memory now and is never
        # needed again -- delete it from Blob storage right away so nothing
        # a user uploads is left sitting in storage. This runs alongside the
        # (potentially slow) PDF processing so it adds no extra latency.
        # (The preview sweep is NOT run here: listing a whole prefix can be
        # slow as the store grows, and this request's response shouldn't
        # wait on it -- the frontend kicks off /api/awraq/cleanup separately
        # once results are shown, and the daily Cron is the backstop.)
        result, _ = await asyncio.gather(
            asyncio.to_thread(
                generate_awraq_sets,
                content,
                final_size=final_size,
                pages_per_set=pages_per_set,
                margin_mm=margin_mm,
                gutter_mm=gutter_mm,
                split_sides=split_sides,
            ),
            _delete_blob_safe(payload.blob_url),
        )

        run_id = uuid.uuid4().hex
        upload_jobs = []  # list of (kind, set_index, coroutine)
        for s in result["sets"]:
            padded = f"{s['set_index']:02d}"
            upload_jobs.append(("combined", s["set_index"], _upload_preview_to_blob(
                s["combined_pdf"], f"awraq-previews/{run_id}/Set_{padded}.pdf"
            )))
            if s.get("fronts_pdf") is not None:
                upload_jobs.append(("fronts", s["set_index"], _upload_preview_to_blob(
                    s["fronts_pdf"], f"awraq-previews/{run_id}/Set_{padded}_FRONTS.pdf"
                )))
                upload_jobs.append(("backs", s["set_index"], _upload_preview_to_blob(
                    s["backs_pdf"], f"awraq-previews/{run_id}/Set_{padded}_BACKS.pdf"
                )))

        upload_results = await asyncio.gather(*(job[2] for job in upload_jobs))
        preview_urls = {(kind, idx): url for (kind, idx, _), url in zip(upload_jobs, upload_results) if url}

        sets_json = []
        for s in result["sets"]:
            entry = {
                "set_index": s["set_index"],
                "page_start": s["page_start"],
                "page_end": s["page_end"],
                "real_page_count": s["real_page_count"],
                "blank_pages_added": s["blank_pages_added"],
                "sheet_count": s["sheet_count"],
                "total_set_pages": s["total_set_pages"],
                "combined_pdf_base64": base64.b64encode(s["combined_pdf"]).decode("ascii"),
            }
            if url := preview_urls.get(("combined", s["set_index"])):
                entry["combined_pdf_url"] = url
            if s.get("fronts_pdf") is not None:
                entry["fronts_pdf_base64"] = base64.b64encode(s["fronts_pdf"]).decode("ascii")
                entry["backs_pdf_base64"] = base64.b64encode(s["backs_pdf"]).decode("ascii")
                if url := preview_urls.get(("fronts", s["set_index"])):
                    entry["fronts_pdf_url"] = url
                if url := preview_urls.get(("backs", s["set_index"])):
                    entry["backs_pdf_url"] = url
            sets_json.append(entry)

        db.log_usage(
            "awraq", bytes_in=len(content), units=result["total_source_pages"],
            unit_label="pages", user_hash=_user_hash(request), is_admin=_is_admin_device(request), **_geo_kwargs(request),
        )

        return JSONResponse(content={
            "success": True,
            "filename": payload.filename,
            "total_source_pages": result["total_source_pages"],
            "final_size": result["final_size"],
            "sheet_size": result["sheet_size"],
            "pages_per_set": result["pages_per_set"],
            "num_sets": result["num_sets"],
            "sets": sets_json,
        })
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        print(f"Error in /api/awraq/convert: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to generate Awraq sets: {str(e)}")


class PaginationFromBlobRequest(BaseModel):
    blob_url: str
    filename: str = "document"
    options: Dict[str, Any] = {}


@app.post("/api/add-page-numbers/from-blob")
async def add_page_numbers_from_blob(payload: PaginationFromBlobRequest, request: Request):
    """
    Same pagination as /api/add-page-numbers, but for a file already
    uploaded to Vercel Blob storage by the browser instead of sent as a
    multipart request body. Vercel Serverless Functions hard-cap both the
    request and the response body at 4.5MB (confirmed live: a page-numbers
    request over that size came back 413 FUNCTION_PAYLOAD_TOO_LARGE), so
    pagination.js switches to this path -- upload direct to Blob, then send
    just the resulting blob_url -- for any file past a conservative size
    threshold. The paginated output is itself uploaded to Blob and its URL
    returned (rather than streamed back in the response), for the same
    reason: stamping a header/footer onto a file close to that limit would
    likely push the output over it too.
    """
    try:
        filename = payload.filename or "document"
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if ext not in PAGINATOR_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file type '.{ext}'. Please upload a .docx, .pdf or image file to paginate."
            )
        if not payload.blob_url:
            raise HTTPException(status_code=400, detail="Missing uploaded file reference.")

        try:
            content = await asyncio.to_thread(_download_blob, payload.blob_url)
        except requests.RequestException as e:
            raise HTTPException(status_code=400, detail=f"Could not retrieve the uploaded file: {e}")

        if not content:
            raise HTTPException(status_code=400, detail="Uploaded document is empty.")

        # The upload has been read into memory now and is never needed again
        # -- delete it from Blob storage right away, alongside the (possibly
        # slow) pagination itself, so nothing a user uploads is left sitting
        # in storage and this doesn't add extra latency to the response.
        (result_bytes, media_type), _ = await asyncio.gather(
            asyncio.to_thread(add_page_numbers_any, content, filename, payload.options),
            _delete_blob_safe(payload.blob_url),
        )

        db.log_usage("pagination", bytes_in=len(content), units=1, unit_label="documents", user_hash=_user_hash(request), is_admin=_is_admin_device(request), **_geo_kwargs(request))

        base_name = os.path.splitext(filename)[0]
        output_pathname = f"pagination-outputs/{uuid.uuid4().hex}/{base_name}_paginated.{ext}"
        download_url = await _upload_preview_to_blob(result_bytes, output_pathname, content_type=media_type)

        if download_url:
            return JSONResponse(content={
                "success": True,
                "download_url": download_url,
                "filename": f"{base_name}_paginated.{ext}",
                "media_type": media_type,
            })

        # Blob storage unavailable for some reason (missing token, upload
        # error) -- fall back to inline base64, same safety net as Awraq's
        # preview upload.
        return JSONResponse(content={
            "success": True,
            "content_base64": base64.b64encode(result_bytes).decode("ascii"),
            "filename": f"{base_name}_paginated.{ext}",
            "media_type": media_type,
        })
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        print(f"Error in /api/add-page-numbers/from-blob: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to insert page numbers: {str(e)}")


# ---------------------------------------------------------------------------
# Office Converter: PDF <-> Word / Excel / PowerPoint / JPG / HTML / Markdown
# ---------------------------------------------------------------------------
# Every conversion here is relayed to a small, already-deployed, free Render
# service (it has LibreOffice + Ghostscript installed, which a Vercel
# serverless function can't run -- and since that's needed for the
# Office -> PDF direction anyway, the PDF -> Office directions are relayed
# too, so nothing new is bundled into this function). Mirrors the existing
# Vercel + Render split already used for OCR in this repo (render.yaml's
# lsd-ocr-service) -- the browser only ever talks to lsd-ocr.vercel.app.

OFFICE_CONVERT_TARGETS = {
    "pdf": ["docx", "xlsx", "pptx", "jpg", "html", "markdown"],
    "docx": ["pdf"],
    "xlsx": ["pdf"],
    "pptx": ["pdf"],
}

OFFICE_CONVERT_RELAY_URL = os.environ.get(
    "OFFICE_CONVERT_RELAY_URL", "https://pdf-file-converter-lcdocr.onrender.com"
)
OFFICE_CONVERT_RELAY_SECRET = os.environ.get("OFFICE_CONVERT_RELAY_SECRET", "")


@app.get("/api/office/formats")
async def office_convert_formats():
    """Lists which target formats each source file extension can convert to."""
    return JSONResponse(content={"success": True, "supported": OFFICE_CONVERT_TARGETS})


def _office_get_ext(filename: str) -> str:
    return filename.lower().rsplit(".", 1)[-1] if "." in filename else ""


def generate_lsd_markdown(text: str, title: str) -> str:
    """Builds a Markdown document from decoded+rule-corrected flat text (the
    same text /api/convert's own `converted_text` returns - proven correct
    by the Jafar-ni-Fitnat regression test). Deliberately NOT built from
    extract_structured_pdf's per-line layout data: that path has its own,
    separate ordering bug for this same fixture (see the comment on the
    "built" branch below) and isn't safe to build on without its own fix
    first."""
    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    body = "\n\n".join(paragraphs)
    return f"# {title}\n\n{body}\n"


def generate_lsd_html(text: str, title: str) -> str:
    """Builds a self-contained HTML document from decoded+rule-corrected
    flat text (see generate_lsd_markdown's docstring for why this uses the
    flat-text path rather than extract_structured_pdf's per-line layout)."""
    import html as html_lib

    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    body = "\n".join(f"<p>{html_lib.escape(p)}</p>" for p in paragraphs)
    escaped_title = html_lib.escape(title)
    return f"""<!DOCTYPE html>
<html dir="rtl" lang="ar">
<head>
<meta charset="utf-8">
<title>{escaped_title}</title>
<style>
  body {{ font-family: "Scheherazade New", "Noto Naskh Arabic", "Amiri", serif; max-width: 800px; margin: 2em auto; padding: 0 1em; line-height: 1.8; color: #1a1a1a; }}
  p {{ margin: 0.6em 0; font-size: 14pt; }}
  h1 {{ text-align: center; }}
</style>
</head>
<body>
<h1>{escaped_title}</h1>
{body}
</body>
</html>
"""


def _relay_convert(content: bytes, filename: str, target_format: str):
    """Sends the file to the Render conversion microservice and returns its
    response (content bytes, media type, content-disposition header)."""
    headers = {}
    if OFFICE_CONVERT_RELAY_SECRET:
        headers["X-Convert-Secret"] = OFFICE_CONVERT_RELAY_SECRET
    resp = requests.post(
        f"{OFFICE_CONVERT_RELAY_URL}/api/convert",
        files={"file": (filename, content)},
        data={"target_format": target_format},
        headers=headers,
        timeout=90,
    )
    resp.raise_for_status()
    return resp.content, resp.headers.get("Content-Type", "application/octet-stream"), resp.headers.get("Content-Disposition")


@app.post("/api/office/convert-lsd")
async def office_convert_lsd(
    request: Request,
    file: UploadFile = File(...),
    target_format: str = Form(...),
):
    """
    Pre-flight step the frontend calls for a PDF source before handing the
    file to the external conversion relay (which has no awareness of legacy
    Lisan al-Dawat font encoding and would silently return mangled text for
    one). Checks whether the PDF is typeset in a known legacy LSD font
    (Al-Fatemi, Al-Kanz, Kanz-al-Marjaan, Kanz-al-Yaqoot, Kanz-al-Lulu, or a
    renamed font with the same broken ToUnicode bug) and tells the frontend
    what to do next:
    - no legacy font, or target is JPG (a rendered picture, unaffected by
      text encoding either way): proceed to the relay as normal.
    - target is Word: the Document & OCR Converter already has a full,
      reviewed decode pipeline for this - redirect there instead of
      duplicating it half-built.
    - target is Excel or PowerPoint: neither has an equivalent repair
      pipeline yet (Excel needs table/column structure detection that
      doesn't exist in this codebase; PowerPoint needs its own relay
      service - see backend/paginator.py's docstring for why python-pptx
      can't be bundled into this same Vercel function). Proceed to the
      relay, but tell the frontend to warn the user first.
    - target is Markdown or HTML: build the file directly from the same
      decode-and-correct pipeline the Document Converter uses (via
      extract_structured_pdf), and return it in place of the relay - these
      formats need no new heavy dependency, so there's no reason to leave
      them broken too.
    """
    filename = file.filename or "upload"
    source_ext = _office_get_ext(filename)
    target_format = target_format.lower().strip()

    if source_ext != "pdf" or target_format == "jpg":
        return JSONResponse(content={"success": True, "action": "relay"})

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    try:
        legacy_text = await asyncio.to_thread(decode_pdf_with_legacy_fonts, content, True)
    except Exception as e:
        print(f"Legacy-font pre-flight check error (falling back to the relay): {e}")
        legacy_text = None

    if not legacy_text:
        return JSONResponse(content={"success": True, "action": "relay"})

    if target_format == "docx":
        return JSONResponse(content={
            "success": True,
            "action": "redirect_converter",
            "message": "This PDF is typeset in a legacy Lisan al-Dawat font. The Document & OCR Converter is built to repair that encoding - this tool isn't. Use it instead for a correctly converted Word file."
        })

    if target_format in ("xlsx", "pptx"):
        pretty = "Excel" if target_format == "xlsx" else "PowerPoint"
        return JSONResponse(content={
            "success": True,
            "action": "relay_with_warning",
            "message": f"This PDF is typeset in a legacy Lisan al-Dawat font. {pretty} conversion doesn't repair that encoding yet, so Lisan al-Dawat text in the result may come out incorrect."
        })

    if target_format not in ("markdown", "html"):
        return JSONResponse(content={"success": True, "action": "relay"})

    # Deliberately uses the flat decoded text (legacy_text, from the
    # pre-flight check above) rather than extract_structured_pdf's per-line
    # layout data: a direct comparison against this exact fixture found
    # that path still produces gibberish for it (the RTL cluster/span
    # ordering fix that made the flat path correct was never carried into
    # the per-line path - the regression test only ever covered the flat
    # one). That's a separate, pre-existing bug - also affecting the
    # "preserve layout" Word export - that needs its own dedicated fix, not
    # one rushed in here. The flat path is proven correct by that same
    # regression test, so it's what this builds on; the tradeoff is no
    # per-line bold/italic/font-size styling.
    rules_dict = get_merged_rules("alkanz_normal")
    converted_text, _ = convert_text(legacy_text, rules=rules_dict, preset_key="alkanz_normal")
    converted_text, _ = strip_low_confidence_markers(converted_text)

    title = os.path.splitext(filename)[0] or "Lisan al Dawat Document"

    if target_format == "markdown":
        result_bytes = generate_lsd_markdown(converted_text, title).encode("utf-8")
        media_type = "text/markdown; charset=utf-8"
        out_ext = "md"
    else:
        result_bytes = generate_lsd_html(converted_text, title).encode("utf-8")
        media_type = "text/html; charset=utf-8"
        out_ext = "html"

    db.log_usage("office", bytes_in=len(content), units=1, unit_label="files", user_hash=_user_hash(request), is_admin=_is_admin_device(request), **_geo_kwargs(request))

    ascii_filename = f"LSD_Converted_Document.{out_ext}"
    encoded_filename = quote(f"{title}.{out_ext}")
    return Response(
        content=result_bytes,
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename=\"{ascii_filename}\"; filename*=UTF-8''{encoded_filename}"}
    )


@app.post("/api/office/convert")
async def office_convert(
    request: Request,
    file: UploadFile = File(...),
    target_format: str = Form(...),
):
    """Converts an uploaded file (PDF, or Word/Excel/PowerPoint) to the
    requested target format and returns it as a downloadable attachment."""
    filename = file.filename or "upload"
    source_ext = _office_get_ext(filename)
    target_format = target_format.lower().strip()

    allowed_targets = OFFICE_CONVERT_TARGETS.get(source_ext, [])
    if target_format not in allowed_targets:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot convert .{source_ext} to {target_format}. "
                   f"Supported targets for .{source_ext}: {allowed_targets}",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    try:
        result_bytes, media_type, disposition = await asyncio.to_thread(
            _relay_convert, content, filename, target_format
        )
    except requests.RequestException as e:
        print(f"Office convert relay error: {e}")
        raise HTTPException(
            status_code=502,
            detail="The conversion helper service is unavailable right now. Please try again shortly.",
        )
    except Exception as e:
        print(f"Office convert error ({source_ext} -> {target_format}): {e}")
        raise HTTPException(status_code=500, detail=f"Conversion failed: {str(e)}")

    db.log_usage("office", bytes_in=len(content), units=1, unit_label="files", user_hash=_user_hash(request), is_admin=_is_admin_device(request), **_geo_kwargs(request))

    headers = {"Content-Disposition": disposition} if disposition else {}
    return Response(content=result_bytes, media_type=media_type, headers=headers)


# Serve static frontend files
frontend_dir = os.path.join(os.path.dirname(__file__), "..", "frontend")
if os.path.exists(frontend_dir):
    app.mount("/static", StaticFiles(directory=frontend_dir), name="static")


@app.get("/")
async def read_root():
    index_file = os.path.join(frontend_dir, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    return {"message": "Lisan al Dawat Non-AI Converter Backend API is running."}


@app.get("/admin")
async def read_admin():
    admin_file = os.path.join(frontend_dir, "admin.html")
    if os.path.exists(admin_file):
        return FileResponse(admin_file)
    return {"message": "Admin page not found."}


@app.get("/converter")
async def read_converter():
    converter_file = os.path.join(frontend_dir, "converter.html")
    if os.path.exists(converter_file):
        return FileResponse(converter_file)
    return {"message": "Converter page not found."}


@app.get("/phonetic")
async def read_phonetic():
    phonetic_file = os.path.join(frontend_dir, "phonetic.html")
    if os.path.exists(phonetic_file):
        return FileResponse(phonetic_file)
    return {"message": "Phonetic typing page not found."}


@app.get("/doubletap")
async def read_doubletap():
    doubletap_file = os.path.join(frontend_dir, "doubletap.html")
    if os.path.exists(doubletap_file):
        return FileResponse(doubletap_file)
    return {"message": "Double-tap letter fix page not found."}


@app.get("/awraq")
async def read_awraq():
    awraq_file = os.path.join(frontend_dir, "awraq.html")
    if os.path.exists(awraq_file):
        return FileResponse(awraq_file)
    return {"message": "Awraq converter page not found."}


@app.get("/office")
async def read_office():
    office_file = os.path.join(frontend_dir, "office.html")
    if os.path.exists(office_file):
        return FileResponse(office_file)
    return {"message": "Office converter page not found."}


@app.post("/api/lisanly/check")
async def dev_lisanly_check(request: Request):
    # Dev-only route (local uvicorn): in production vercel.json routes
    # /api/lisanly/check straight to api/lisanly-check.cjs, which this app
    # never sees. Locally there's no Node function running, so this just
    # forwards the request to the real, already-live production checker -
    # same dictionary, same engine - purely so the converter page's spelling
    # review can be exercised end-to-end without a Vercel dev server.
    import asyncio
    import requests
    body = await request.body()
    try:
        r = await asyncio.to_thread(
            requests.post,
            "https://tools.iqrapedia.in/api/lisanly/check",
            data=body,
            headers={"Content-Type": "application/json"},
            timeout=15,
        )
        return Response(content=r.content, status_code=r.status_code, media_type="application/json")
    except Exception as e:
        return JSONResponse({"error": f"Dev proxy to Lisanly failed: {e}"}, status_code=503)


@app.get("/pagination")
async def read_pagination():
    pagination_file = os.path.join(frontend_dir, "pagination.html")
    if os.path.exists(pagination_file):
        return FileResponse(pagination_file)
    return {"message": "Pagination page not found."}


@app.get("/lisanly")
async def read_lisanly():
    # Dev-only route (local uvicorn): in production vercel.json routes this page,
    # and /api/lisanly/* is served by the Node functions in api/lisanly-*.js, not this app.
    lisanly_file = os.path.join(frontend_dir, "lisanly.html")
    if os.path.exists(lisanly_file):
        return FileResponse(lisanly_file)
    return {"message": "Lisanly page not found."}
