"""
FastAPI backend for the standalone "Universal File Converter" tool.
Completely independent from the LSD OCR app: own routes, own static mount,
no shared code with /backend or /frontend at the repo root.
"""

import asyncio
import os
import threading
import time
import uuid
from urllib.parse import quote

from fastapi import FastAPI, File, UploadFile, Form, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse

from backend.converters import (
    pdf_to_docx,
    pdf_to_xlsx,
    pdf_to_pptx,
    pdf_to_image,
    pdf_to_html,
    pdf_to_markdown,
    pdf_to_pdfa,
    office_to_pdf,
)

app = FastAPI(
    title="Universal File Converter",
    description="Convert between PDF and Word, Excel, PowerPoint, JPG, HTML, PDF/A and Markdown.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# target_format -> (output extension, mime type)
TARGET_FORMATS = {
    "docx": ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "xlsx": ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "pptx": ("pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    "jpg": ("jpg", "image/jpeg"),
    "html": ("html", "text/html"),
    "markdown": ("md", "text/markdown"),
    "pdfa": ("pdf", "application/pdf"),
    "pdf": ("pdf", "application/pdf"),
}

# source extension -> list of target formats it can convert to
SUPPORTED_CONVERSIONS = {
    "pdf": ["docx", "xlsx", "pptx", "jpg", "html", "markdown", "pdfa"],
    "docx": ["pdf"],
    "xlsx": ["pdf"],
    "pptx": ["pdf"],
}


@app.get("/api/formats")
async def get_formats():
    """Lists which target formats each source file extension can convert to."""
    return JSONResponse(content={"success": True, "supported": SUPPORTED_CONVERSIONS})


def _get_ext(filename: str) -> str:
    return filename.lower().rsplit(".", 1)[-1] if "." in filename else ""


# Conversions (especially OCR fallback on image-only PDFs) are CPU-heavy and
# can legitimately take minutes on a free, CPU-limited instance. Run them in
# a worker thread so one slow request doesn't block the whole single-process
# server from answering any other request, and cap the wall-clock time so a
# pathological file fails with a clear error instead of hanging forever.
CONVERT_TIMEOUT_SECONDS = 480

# This runs on a single, memory-limited free instance: OCR on a multi-page
# PDF holds a full-resolution image per page in memory while it builds the
# output file, and two such jobs running at once is enough to exceed the
# instance's memory limit and get the whole service killed and restarted.
# Serializing actual conversion work keeps peak memory to roughly one job's
# worth - a second request still gets accepted and queued, it just waits
# its turn instead of running alongside the first.
CONVERSION_SEMAPHORE = threading.Semaphore(1)


def _dispatch_conversion(source_ext: str, target_format: str, content: bytes):
    is_zip = False
    if source_ext == "pdf":
        if target_format == "docx":
            result_bytes = pdf_to_docx.convert(content)
        elif target_format == "xlsx":
            result_bytes = pdf_to_xlsx.convert(content)
        elif target_format == "pptx":
            result_bytes = pdf_to_pptx.convert(content)
        elif target_format == "jpg":
            result_bytes, is_zip = pdf_to_image.convert(content)
        elif target_format == "html":
            result_bytes = pdf_to_html.convert(content)
        elif target_format == "markdown":
            result_bytes = pdf_to_markdown.convert(content)
        elif target_format == "pdfa":
            result_bytes = pdf_to_pdfa.convert(content)
        else:
            raise HTTPException(status_code=400, detail="Unsupported PDF target format.")
    elif source_ext in ("docx", "xlsx", "pptx") and target_format == "pdf":
        result_bytes = office_to_pdf.convert(content, source_ext)
    else:
        raise HTTPException(status_code=400, detail="Unsupported conversion pair.")
    return result_bytes, is_zip


def _run_conversion(source_ext: str, target_format: str, content: bytes):
    with CONVERSION_SEMAPHORE:
        return _dispatch_conversion(source_ext, target_format, content)


@app.post("/api/convert")
async def convert_file(
    file: UploadFile = File(...),
    target_format: str = Form(...),
):
    """Converts an uploaded file to the requested target format and returns it
    as a downloadable attachment."""
    filename = file.filename or "upload"
    source_ext = _get_ext(filename)
    target_format = target_format.lower().strip()

    if target_format not in TARGET_FORMATS:
        raise HTTPException(status_code=400, detail=f"Unsupported target format: {target_format}")

    allowed_targets = SUPPORTED_CONVERSIONS.get(source_ext, [])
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
        result_bytes, is_zip = await asyncio.wait_for(
            asyncio.to_thread(_run_conversion, source_ext, target_format, content),
            timeout=CONVERT_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=504,
            detail="Conversion took too long and was stopped. Try a shorter file, "
                   "fewer pages, or a different target format.",
        )
    except HTTPException:
        raise
    except Exception as e:
        print(f"Conversion error ({source_ext} -> {target_format}): {e}")
        raise HTTPException(status_code=500, detail=f"Conversion failed: {str(e)}")

    base_name = filename.rsplit(".", 1)[0] if "." in filename else filename
    out_ext, mime_type = TARGET_FORMATS[target_format]
    if is_zip:
        out_ext, mime_type = "zip", "application/zip"

    ascii_name = f"converted.{out_ext}"
    encoded_name = quote(f"{base_name}.{out_ext}")

    return Response(
        content=result_bytes,
        media_type=mime_type,
        headers={
            "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{encoded_name}"
        },
    )


# ---------------------------------------------------------------------------
# Async job API: OCR on image-only PDFs can take minutes per page on a free,
# CPU-limited host, and most hosting proxies (including Render's) kill an
# HTTP request that sits quiet for ~5 minutes without sending any response
# bytes. A single long-held "upload and wait" request can't survive that for
# a multi-page scan, so this starts the conversion in a background thread and
# lets the client poll for completion instead of holding one request open.
# ---------------------------------------------------------------------------
JOBS = {}
JOBS_LOCK = threading.Lock()
JOB_TTL_SECONDS = 3600  # drop finished jobs an hour after creation
JOB_TIMEOUT_SECONDS = 1500  # 25 minutes - generous margin for a large OCR job


def _cleanup_jobs():
    now = time.time()
    with JOBS_LOCK:
        expired = [jid for jid, job in JOBS.items() if now - job["created_at"] > JOB_TTL_SECONDS]
        for jid in expired:
            JOBS.pop(jid, None)


def _run_job(job_id: str, source_ext: str, target_format: str, content: bytes):
    # Runs the actual conversion in its own inner thread and waits on it with
    # a timeout, rather than running it directly: a plain Python thread can't
    # be force-killed, so if it ever truly hangs, this still reports a clear
    # error back to the client instead of leaving the job "pending" forever
    # (the orphaned inner thread just runs out its course in the background).
    done = threading.Event()
    outcome = {}

    def worker():
        try:
            outcome["result"] = _run_conversion(source_ext, target_format, content)
        except HTTPException as e:
            outcome["error"] = e.detail
        except Exception as e:
            print(f"Conversion job {job_id} error ({source_ext} -> {target_format}): {e}")
            outcome["error"] = str(e)
        finally:
            done.set()

    threading.Thread(target=worker, daemon=True).start()
    finished = done.wait(timeout=JOB_TIMEOUT_SECONDS)

    with JOBS_LOCK:
        if not finished:
            JOBS[job_id].update(status="error", error="Conversion took too long and was stopped.")
        elif "error" in outcome:
            JOBS[job_id].update(status="error", error=outcome["error"])
        else:
            result_bytes, is_zip = outcome["result"]
            JOBS[job_id].update(status="done", result_bytes=result_bytes, is_zip=is_zip)


@app.post("/api/convert/start")
async def convert_start(file: UploadFile = File(...), target_format: str = Form(...)):
    """Accepts the file, starts the conversion in the background, and returns
    immediately with a job id to poll instead of waiting on the result."""
    filename = file.filename or "upload"
    source_ext = _get_ext(filename)
    target_format = target_format.lower().strip()

    if target_format not in TARGET_FORMATS:
        raise HTTPException(status_code=400, detail=f"Unsupported target format: {target_format}")

    allowed_targets = SUPPORTED_CONVERSIONS.get(source_ext, [])
    if target_format not in allowed_targets:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot convert .{source_ext} to {target_format}. "
                   f"Supported targets for .{source_ext}: {allowed_targets}",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    _cleanup_jobs()

    job_id = uuid.uuid4().hex
    base_name = filename.rsplit(".", 1)[0] if "." in filename else filename
    with JOBS_LOCK:
        JOBS[job_id] = {
            "status": "pending",
            "created_at": time.time(),
            "base_name": base_name,
            "target_format": target_format,
            "result_bytes": None,
            "is_zip": False,
            "error": None,
        }

    threading.Thread(
        target=_run_job, args=(job_id, source_ext, target_format, content), daemon=True
    ).start()

    return JSONResponse(content={"success": True, "job_id": job_id})


@app.get("/api/convert/status/{job_id}")
async def convert_status(job_id: str):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found or expired.")
    return JSONResponse(content={"status": job["status"], "error": job.get("error")})


@app.get("/api/convert/result/{job_id}")
async def convert_result(job_id: str):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found or expired.")
    if job["status"] == "pending":
        raise HTTPException(status_code=409, detail="Conversion still in progress.")
    if job["status"] == "error":
        raise HTTPException(status_code=500, detail=job.get("error") or "Conversion failed.")

    out_ext, mime_type = TARGET_FORMATS[job["target_format"]]
    if job["is_zip"]:
        out_ext, mime_type = "zip", "application/zip"

    ascii_name = f"converted.{out_ext}"
    encoded_name = quote(f"{job['base_name']}.{out_ext}")

    return Response(
        content=job["result_bytes"],
        media_type=mime_type,
        headers={
            "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{encoded_name}"
        },
    )


# Serve static frontend files for this tool only
frontend_dir = os.path.join(os.path.dirname(__file__), "..", "frontend")
if os.path.exists(frontend_dir):
    app.mount("/static", StaticFiles(directory=frontend_dir), name="static")


@app.get("/")
async def read_root():
    index_file = os.path.join(frontend_dir, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    return {"message": "Universal File Converter backend is running."}
