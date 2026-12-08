"""In-process priority job queue, upload registry and automatic file cleanup.

shortcut: state lives in this process (single server). Move to Redis + RQ and shared storage when running
several conversion servers (see docs/ARCHITECTURE.md).
"""
import itertools
import logging
import queue
import re
import secrets
import shutil
import threading
import time
import traceback
import unicodedata
import zipfile
from datetime import timedelta
from pathlib import Path

from sqlalchemy import update

from . import config, engines, tools
from .db import ErrorLog, Job, SessionLocal, now

log = logging.getLogger("pagelyo.jobs")

UPLOADS = {}  # file_id -> {owner, name, kind, size, path, pages, created}
RUNTIME = {}  # job_id -> {owner, progress, result, out_dir, created}
_lock = threading.Lock()
_queue = queue.PriorityQueue()
_seq = itertools.count()
_started = False


def safe_name(name, default="file"):
    name = unicodedata.normalize("NFKD", Path(name or "").name).encode("ascii", "ignore").decode()
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name).strip(" .")[:120]
    return name or default


def register_upload(owner, file_id, name, kind, size, path, pages=None):
    with _lock:
        UPLOADS[file_id] = {"owner": owner, "name": safe_name(name), "kind": kind, "size": size,
                            "path": Path(path), "pages": pages, "created": time.time()}


def get_upload(owner, file_id):
    with _lock:
        u = UPLOADS.get(file_id)
    return u if u and u["owner"] == owner and u["path"].exists() else None


def submit(tool, uploads, opts, owner, user_id, client_key, priority):
    job_id = secrets.token_hex(12)
    job_dir = config.TMP_DIR / "jobs" / job_id
    in_dir = job_dir / "in"
    in_dir.mkdir(parents=True)
    paths, used = [], set()
    for u in uploads:
        stem = Path(u["name"]).stem or "file"
        name = f"{stem}{u['path'].suffix}"
        i = 1
        while name.lower() in used:
            i += 1
            name = f"{stem}-{i}{u['path'].suffix}"
        used.add(name.lower())
        dest = in_dir / name
        shutil.move(str(u["path"]), dest)
        paths.append(dest)
        with _lock:
            UPLOADS.pop(next((k for k, v in UPLOADS.items() if v is u), None), None)
    with SessionLocal() as db:
        db.add(Job(id=job_id, user_id=user_id, client_key=client_key, tool=tool, files_in=len(paths),
                   bytes_in=sum(u["size"] for u in uploads)))
        db.commit()
    with _lock:
        RUNTIME[job_id] = {"owner": owner, "progress": 0.0, "result": None, "out_dir": job_dir / "out",
                           "created": time.time()}
    _queue.put((priority, next(_seq), job_id, tool, paths, opts))
    return job_id


def status(job_id, owner):
    with _lock:
        rt = RUNTIME.get(job_id)
    if not rt or rt["owner"] != owner:
        return None
    with SessionLocal() as db:
        job = db.get(Job, job_id)
    if not job:
        return None
    out = {"id": job_id, "tool": job.tool, "status": job.status, "progress": round(rt["progress"], 2),
           "error": job.error or None}
    if job.status == "queued":
        out["position"] = sum(1 for item in list(_queue.queue) if item[2] != job_id and item[0] <= 3)
    if job.status == "done" and rt["result"]:
        r = rt["result"]
        out.update({"filename": r["file"].name, "size": r["file"].stat().st_size if r["file"].exists() else 0,
                    "text": r.get("text"), "before": r.get("before"), "after": r.get("after"),
                    "count": r.get("count"), "ocr": r.get("ocr"),
                    "expires_in": max(0, int(config.FILE_TTL_MINUTES * 60 - (time.time() - rt["created"])))})
    return out


def result_file(job_id, owner):
    with _lock:
        rt = RUNTIME.get(job_id)
    if not rt or rt["owner"] != owner or not rt["result"]:
        return None
    f = rt["result"]["file"]
    return f if f.exists() else None


def _run(job_id, tool, paths, opts):
    with _lock:
        rt = RUNTIME[job_id]
    out_dir = rt["out_dir"]

    def progress(p):
        rt["progress"] = max(rt["progress"], min(float(p), 1.0))

    spec = tools.TOOLS[tool]
    if spec["combine"] == "one" and len(paths) > 1:  # batch: run per file, zip results
        results = []
        for i, p in enumerate(paths):
            sub = out_dir / f"{i:03d}"
            r = engines.run(tool, [p], sub, opts, lambda f, i=i: progress((i + f) / len(paths)))
            results.append(r["file"])
        archive = out_dir / f"{tool}-batch.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
            names = set()
            for f in results:
                n = f.name
                while n in names:
                    n = f"{f.stem}-{len(names)}{f.suffix}"
                names.add(n)
                z.write(f, n)
        return {"file": archive, "count": len(results)}
    return engines.run(tool, paths, out_dir, opts, progress)


def _worker():
    while True:
        _prio, _n, job_id, tool, paths, opts = _queue.get()
        started = time.time()
        with SessionLocal() as db:
            db.execute(update(Job).where(Job.id == job_id).values(status="running"))
            db.commit()
        values = {}
        try:
            result = _run(job_id, tool, paths, opts)
            with _lock:
                RUNTIME[job_id]["result"] = result
                RUNTIME[job_id]["progress"] = 1.0
            values = {"status": "done", "filename": result["file"].name[:255],
                      "bytes_out": result["file"].stat().st_size}
        except engines.EngineError as e:
            values = {"status": "failed", "error": e.code}
        except Exception as e:
            log.exception("job %s failed", job_id)
            values = {"status": "failed", "error": "internal_error"}
            with SessionLocal() as db:  # log the error, never the document
                db.add(ErrorLog(where=f"job:{tool}", message=f"{type(e).__name__}: {str(e)[:500]}\n"
                                                             f"{traceback.format_exc()[-2000:]}"))
                db.commit()
        finally:
            shutil.rmtree(paths[0].parent, ignore_errors=True)  # inputs deleted right after processing
            values["duration_ms"] = int((time.time() - started) * 1000)
            values["finished_at"] = now()
            with SessionLocal() as db:
                db.execute(update(Job).where(Job.id == job_id).values(**values))
                db.commit()
            _queue.task_done()


def cleanup(max_age_seconds=None):
    """Delete expired results and uploads. Runs every minute."""
    ttl = max_age_seconds if max_age_seconds is not None else config.FILE_TTL_MINUTES * 60
    limit = time.time() - ttl
    expired = []
    with _lock:
        for job_id, rt in list(RUNTIME.items()):
            if rt["created"] < limit and (rt["result"] is not None or rt["progress"] >= 1 or rt["created"] < limit - 3600):
                expired.append(job_id)
                RUNTIME.pop(job_id)
        for fid, u in list(UPLOADS.items()):
            if u["created"] < limit:
                UPLOADS.pop(fid)
                u["path"].unlink(missing_ok=True)
    for job_id in expired:
        shutil.rmtree(config.TMP_DIR / "jobs" / job_id, ignore_errors=True)
    if expired:
        with SessionLocal() as db:
            db.execute(update(Job).where(Job.id.in_(expired), Job.status == "done").values(status="expired"))
            db.commit()
    # orphans on disk (e.g. after a crash)
    for folder in (config.TMP_DIR / "jobs", config.TMP_DIR / "uploads"):
        if folder.exists():
            for p in folder.iterdir():
                if p.stat().st_mtime < limit - 60 and p.name.split(".")[0] not in RUNTIME and p.stem not in UPLOADS:
                    shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
    return len(expired)


def _cleaner():
    while True:
        time.sleep(60)
        try:
            cleanup()
        except Exception:
            log.exception("cleanup failed")


def recover_interrupted():
    """On startup: jobs left queued/running by a crash or restart are failed, temp files wiped."""
    with SessionLocal() as db:
        db.execute(update(Job).where(Job.status.in_(["queued", "running"]))
                   .values(status="failed", error="interrupted", finished_at=now()))
        db.execute(update(Job).where(Job.status == "done", Job.created_at < now() - timedelta(minutes=config.FILE_TTL_MINUTES))
                   .values(status="expired"))
        db.commit()
    for folder in ("jobs", "uploads"):
        shutil.rmtree(config.TMP_DIR / folder, ignore_errors=True)
        (config.TMP_DIR / folder).mkdir(parents=True, exist_ok=True)


def start():
    global _started
    if _started:
        return
    _started = True
    recover_interrupted()
    for _ in range(config.WORKERS):
        threading.Thread(target=_worker, daemon=True).start()
    threading.Thread(target=_cleaner, daemon=True).start()
