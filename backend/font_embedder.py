"""
True font embedding for generated .docx exports.

Today, generate_lsd_docx/generate_lsd_docx_structured only set a font NAME
(w:rFonts) on each run -- the actual font file never travels with the
document. If the recipient's machine doesn't have that font installed,
Word silently falls back to something else, and the document looks wrong
(often also mis-rendering RTL/alignment, since a fallback font can lack
the shaping Word expects). This module makes the docx actually carry the
font's bytes, so it looks right everywhere.

Deliberately scoped to ONE font for now (Kanz-al-Lulu) at the caller's
explicit request -- see _ALLOWED_FONT_FILES below. Adding another font
later means adding its filename here; everything else (the legality
check, the OOXML mechanics) already applies to any TrueType font.

Why this can't be a one-time check: /api/fonts lists every file in
frontend/fonts/, and /api/upload-font lets anyone add to that same
shared, global, unauthenticated folder. A font's embedding legality
(OS/2.fsType) must therefore be re-checked at export time, every time --
never assumed from a previous check or from the filename alone.
"""

import io
import os
import re
import uuid
import zipfile
from typing import Dict, Optional, Tuple

from fontTools.ttLib import TTFont
from fontTools import subset as ft_subset

# Filenames (as they sit in frontend/fonts/) this module is allowed to
# embed. Matched case-insensitively against the request's font_name after
# stripping separators -- see resolve_embeddable_font().
_ALLOWED_FONT_FILES = {
    "kanzallulu": "Kanz-al-Lulu.ttf",
}

_FONTS_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend", "fonts")

# OS/2.fsType bit: set => the font's license forbids embedding, full stop,
# regardless of which other bits are also set (ECMA-376 / OpenType spec).
_FSTYPE_RESTRICTED_LICENSE = 0x0002

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
_FONTTABLE_RELTYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/fontTable"
_FONT_RELTYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/font"
_FONTTABLE_CONTENTTYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.fontTable+xml"


def _normalize(name: str) -> str:
    return "".join(ch for ch in (name or "").lower() if ch.isalnum())


def resolve_embeddable_font(requested_font_name: str) -> Optional[Tuple[str, str]]:
    """
    If `requested_font_name` (whatever label the frontend sent -- "Kanz al
    Lulu", "Kanz-al-Lulu", etc.) refers to a font this module is allowed
    to embed, and that font's own license permits embedding right now,
    returns (real_family_name, font_file_path). `real_family_name` is
    read from the font's own name table -- the exact string callers
    should use both as the docx's w:rFonts value and later pass back
    into embed_font(), so the two always agree. Returns None otherwise
    (unknown font, file missing, or its fsType forbids embedding) --
    callers should fall back to today's font-name-only behavior.
    """
    key = _normalize(requested_font_name)
    fname = _ALLOWED_FONT_FILES.get(key)
    if not fname:
        return None
    path = os.path.join(_FONTS_DIR, fname)
    if not os.path.isfile(path):
        return None
    font = None
    try:
        font = TTFont(path, lazy=True)
        fs_type = font["OS/2"].fsType
        if fs_type & _FSTYPE_RESTRICTED_LICENSE:
            return None
        family_name = font["name"].getDebugName(1) or font["name"].getDebugName(4)
        return (family_name, path) if family_name else None
    except Exception:
        return None
    finally:
        if font is not None:
            font.close()


def _obfuscate(font_bytes: bytes, guid_bytes: bytes) -> bytes:
    """
    ECMA-376 Part 1 (17.8.3) font data obfuscation: XOR each of the first
    32 bytes with the GUID's bytes taken in reverse, cycling every 16
    bytes. Applying this same function again de-obfuscates (XOR is its
    own inverse), which is how Word reads an embedded font back out.
    """
    data = bytearray(font_bytes)
    for i in range(min(32, len(data))):
        data[i] ^= guid_bytes[15 - (i % 16)]
    return bytes(data)


def _subset_font_bytes(font_path: str, used_text: str) -> bytes:
    """
    Keeps the embedded font small: only the glyphs for characters that
    actually appear in this document (plus plain ASCII/digits as a safety
    net for page numbers, titles, etc.) travel with it, instead of the
    full ~500KB file every time.
    """
    text = (used_text or "") + " 0123456789.,:;!?()-\u2013\u2014\u200c\u200d\u00a0"
    font = TTFont(font_path)
    try:
        subsetter = ft_subset.Subsetter()
        subsetter.populate(text=text)
        subsetter.subset(font)
        buf = io.BytesIO()
        font.save(buf)
        return buf.getvalue()
    finally:
        font.close()


_W_T_RE = re.compile(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", re.DOTALL)


def _unescape_xml(s: str) -> str:
    return (
        s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
        .replace("&apos;", "'").replace("&amp;", "&")
    )


def _extract_docx_text(parts: Dict[str, bytes]) -> str:
    """
    Every character that could possibly be rendered in the embedded font
    -- the title, fixed banner lines like the Bismillah, page headers,
    the actual body text -- regardless of which function in
    docx_generator.py put it there. Subsetting from this (rather than
    from, say, just the caller's raw input text) can't miss a string a
    caller forgot to pass in: it reads back exactly what generate_lsd_docx
    /generate_lsd_docx_structured actually wrote.
    """
    chunks = []
    for name, data in parts.items():
        if name == "word/document.xml" or re.match(r"word/(header|footer)\d*\.xml$", name):
            try:
                text = data.decode("utf-8")
            except Exception:
                continue
            chunks.extend(_unescape_xml(m) for m in _W_T_RE.findall(text))
    return "".join(chunks)


def embed_font(docx_bytes: bytes, font_family_name: str, font_path: str, used_text: str = "") -> bytes:
    """
    Returns a new .docx (as bytes) with `font_family_name` embedded, so
    the document looks right even on a machine that doesn't have the
    font installed. `font_family_name` and `font_path` must be exactly
    what resolve_embeddable_font() returned -- this function does not
    re-check legality itself, since the caller already did so moments
    earlier in the same request. `used_text` is optional extra text to
    guarantee glyph coverage for (e.g. before the docx exists) -- the
    document's own text (title, headers, body) is always included
    automatically; see _extract_docx_text.

    Every .docx python-docx produces already has its own word/fontTable.xml
    (listing the document's theme fonts, e.g. Cambria/Calibri/Times New
    Roman) and, usually, no word/_rels/fontTable.xml.rels at all -- so the
    new font has to be merged into those existing parts, not just written
    on top of them (an earlier version of this function did that, and
    silently produced a .docx with two conflicting fontTable.xml entries).
    """
    with zipfile.ZipFile(io.BytesIO(docx_bytes), "r") as zin:
        parts = {item.filename: zin.read(item.filename) for item in zin.infolist()}

    subset_bytes = _subset_font_bytes(font_path, used_text + _extract_docx_text(parts))
    guid_bytes = uuid.uuid4().bytes
    obfuscated = _obfuscate(subset_bytes, guid_bytes)
    guid_str = "{" + str(uuid.UUID(bytes=guid_bytes)).upper() + "}"

    rel_id, part_name, rels_xml = _merge_font_table_rels(parts.get("word/_rels/fontTable.xml.rels"))
    parts["word/_rels/fontTable.xml.rels"] = rels_xml
    parts["word/fontTable.xml"] = _merge_font_table_xml(
        parts.get("word/fontTable.xml"), font_family_name, rel_id, guid_str
    )
    parts[f"word/{part_name}"] = obfuscated
    parts["[Content_Types].xml"] = _patch_content_types(
        parts.get("[Content_Types].xml") or _MINIMAL_CONTENT_TYPES
    )
    parts["word/_rels/document.xml.rels"] = _patch_document_rels(
        parts.get("word/_rels/document.xml.rels") or _EMPTY_RELS
    )
    if "word/settings.xml" in parts:
        parts["word/settings.xml"] = _patch_settings(parts["word/settings.xml"])

    out_buf = io.BytesIO()
    with zipfile.ZipFile(out_buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for filename, data in parts.items():
            zout.writestr(filename, data)
    return out_buf.getvalue()


_EMPTY_RELS = (
    b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    b'<Relationships xmlns="' + _PKG_REL_NS.encode() + b'"></Relationships>'
)

_MINIMAL_CONTENT_TYPES = (
    b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    b'<Types xmlns="' + _CT_NS.encode() + b'"></Types>'
)


def _new_font_entry_xml(family_name: str, rel_id: str, guid_str: str) -> str:
    escaped = (
        family_name.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )
    return (
        f'<w:font w:name="{escaped}">'
        '<w:charset w:val="00"/>'
        '<w:family w:val="auto"/>'
        '<w:pitch w:val="variable"/>'
        f'<w:embedRegular r:id="{rel_id}" w:fontKey="{guid_str}"/>'
        "</w:font>"
    )


def _merge_font_table_xml(existing: Optional[bytes], family_name: str, rel_id: str, guid_str: str) -> bytes:
    """
    Adds our <w:font> entry alongside whatever fontTable.xml already
    declares (python-docx's default template lists the theme fonts --
    Cambria, Calibri, Times New Roman, etc. -- here), rather than
    replacing the file outright.
    """
    new_entry = _new_font_entry_xml(family_name, rel_id, guid_str)
    if not existing:
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            f'<w:fonts xmlns:w="{_W_NS}" xmlns:r="{_R_NS}">{new_entry}</w:fonts>'
        ).encode("utf-8")
    text = existing.decode("utf-8")
    close_tag = "</w:fonts>"
    idx = text.rfind(close_tag)
    if idx == -1:
        # Malformed/unexpected existing part -- don't guess, don't crash.
        return existing
    return (text[:idx] + new_entry + text[idx:]).encode("utf-8")


def _merge_font_table_rels(existing: Optional[bytes]) -> Tuple[str, str, bytes]:
    """
    Returns (new_relationship_id, fntdata_part_name, merged_rels_xml).
    Picks an Id/filename that doesn't collide with anything already in
    the file (there normally is nothing yet -- word/_rels/fontTable.xml.rels
    usually doesn't exist at all until a document embeds its first font).
    """
    if not existing:
        rel_id, part_name = "rIdFont1", "fonts/font1.fntdata"
        xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            f'<Relationships xmlns="{_PKG_REL_NS}">'
            f'<Relationship Id="{rel_id}" Type="{_FONT_RELTYPE}" Target="{part_name}"/>'
            "</Relationships>"
        ).encode("utf-8")
        return rel_id, part_name, xml

    text = existing.decode("utf-8")
    n = 1
    while f'Id="rIdFont{n}"' in text:
        n += 1
    rel_id, part_name = f"rIdFont{n}", f"fonts/font{n}.fntdata"
    new_rel = f'<Relationship Id="{rel_id}" Type="{_FONT_RELTYPE}" Target="{part_name}"/>'
    close_tag = "</Relationships>"
    idx = text.rfind(close_tag)
    if idx == -1:
        return rel_id, part_name, existing
    return rel_id, part_name, (text[:idx] + new_rel + text[idx:]).encode("utf-8")


def _patch_document_rels(data: bytes) -> bytes:
    text = data.decode("utf-8")
    if _FONTTABLE_RELTYPE in text:
        return data
    new_rel = f'<Relationship Id="rIdFontTable1" Type="{_FONTTABLE_RELTYPE}" Target="fontTable.xml"/>'
    close_tag = "</Relationships>"
    idx = text.rfind(close_tag)
    if idx == -1:
        return data
    return (text[:idx] + new_rel + text[idx:]).encode("utf-8")


def _patch_content_types(data: bytes) -> bytes:
    text = data.decode("utf-8")
    additions = ""
    if 'PartName="/word/fontTable.xml"' not in text:
        additions += f'<Override PartName="/word/fontTable.xml" ContentType="{_FONTTABLE_CONTENTTYPE}"/>'
    if 'Extension="fntdata"' not in text:
        additions += '<Default Extension="fntdata" ContentType="application/x-font-data"/>'
    if not additions:
        return data
    close_tag = "</Types>"
    idx = text.rfind(close_tag)
    if idx == -1:
        return data
    return (text[:idx] + additions + text[idx:]).encode("utf-8")


def _patch_settings(data: bytes) -> bytes:
    text = data.decode("utf-8")
    if "embedTrueTypeFonts" in text:
        return data
    additions = '<w:embedTrueTypeFonts/><w:saveSubsetFonts/>'
    close_tag = "</w:settings>"
    idx = text.rfind(close_tag)
    if idx == -1:
        return data
    return (text[:idx] + additions + text[idx:]).encode("utf-8")
