#!/usr/bin/env python3
"""GitHub Actions worker: claims or runs a recording split job against the Apps Script backend.

Privacy:
  - Never commits audio, names, or results to the repository.
  - Never prints tokens or secrets.
  - Uploads clips directly to the private "Bhajan Member Clips" Drive folder via resumable upload.
"""
import base64, json, os, sys, tempfile, urllib.error, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import split_recording as sr

API_URL = os.environ.get(
    "BHAJAN_API_URL",
    "https://script.google.com/macros/s/AKfycbyfEQzO4XhQ1TghgSs2DTZvbVa5BWqk6loSX5IqLiRbJuXGVIXXdavoQt9jRbbSHhq0/exec",
)
DOWNLOAD_CHUNK = 2 * 1024 * 1024   # 2 MB per request


def call_worker(action, payload):
    body = json.dumps({"fn": "splitWorker", "args": [action, payload]}).encode("utf-8")
    req = urllib.request.Request(
        API_URL,
        data=body,
        headers={"Content-Type": "text/plain;charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not data or not data.get("ok"):
        raise RuntimeError((data or {}).get("error") or ("splitWorker(%s) failed" % action))
    return data


def download_recording(job_id, job_token, dest_path):
    offset = 0
    total = None
    with open(dest_path, "wb") as out:
        while True:
            r = call_worker("download", {
                "jobId": job_id,
                "jobToken": job_token,
                "offset": offset,
                "length": DOWNLOAD_CHUNK,
            })
            raw = base64.b64decode(r["b64"])
            if not raw:
                break
            out.write(raw)
            offset = int(r.get("nextOffset") or (offset + len(raw)))
            total = int(r.get("size") or 0)
            if total and offset >= total:
                break
            if r.get("done"):
                break
    return os.path.getsize(dest_path)


def upload_clip(job_id, job_token, file_path, file_name):
    size = os.path.getsize(file_path)
    sess = call_worker("uploadSession", {
        "jobId": job_id,
        "jobToken": job_token,
        "name": file_name,
        "mime": "audio/mp4",
        "size": size,
    })
    upload_url = sess["uploadUrl"]
    with open(file_path, "rb") as f:
        data = f.read()
    req = urllib.request.Request(
        upload_url,
        data=data,
        headers={
            "Content-Type": "audio/mp4",
            "Content-Length": str(len(data)),
            "Content-Range": "bytes 0-%d/%d" % (len(data) - 1, len(data)),
        },
        method="PUT",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        meta = json.loads(resp.read().decode("utf-8"))
    file_id = meta.get("id")
    if not file_id:
        raise RuntimeError("Drive upload did not return a file id")
    return file_id


def ddmmyyyy(ymd):
    parts = str(ymd or "").split("-")
    if len(parts) == 3:
        return "%s.%s.%s" % (parts[2], parts[1], parts[0])
    return str(ymd or "")


def run_job(job, job_token):
    job_id = job["id"]
    date_ymd = job["date"]
    date_dmy = ddmmyyyy(date_ymd)
    mode = job.get("mode") or "auto"
    segments = job.get("segments") or []
    n = int(job.get("n") or len(segments) or 1)

    with tempfile.TemporaryDirectory(prefix="bhajan-split-") as tmp:
        rec_path = os.path.join(tmp, "recording.audio")
        out_dir = os.path.join(tmp, "clips")
        bytes_dl = download_recording(job_id, job_token, rec_path)
        print("Downloaded recording (%d bytes) for %s, mode=%s, N=%d" % (bytes_dl, date_ymd, mode, n))

        if mode == "cuts" and job.get("cuts"):
            times = [float(c["time"] if isinstance(c, dict) else c) for c in job["cuts"]]
            res = sr.analyse_manual(rec_path, times)
        else:
            res = sr.analyse(rec_path, n)

        if not res.get("ok"):
            call_worker("result", {
                "jobId": job_id,
                "jobToken": job_token,
                "ok": False,
                "error": res.get("error") or "Could not find enough gaps",
                "duration": res.get("total") or 0,
                "envelope": res.get("envelope") or [],
            })
            print("Splitter reported error:", res.get("error"))
            return

        written = sr.cut_clips(rec_path, res["cuts"], segments, out_dir, date_dmy)
        uploaded = []
        for idx, w in enumerate(written):
            seg = segments[idx] if idx < len(segments) else {}
            if w.get("skipped"):
                uploaded.append({
                    "order": idx + 1,
                    "skipped": True,
                    "start": w["start"],
                    "end": w["end"],
                    "why": w.get("why") or "",
                })
                continue
            fpath = os.path.join(out_dir, w["file"])
            fid = upload_clip(job_id, job_token, fpath, w["file"])
            uploaded.append({
                "order": idx + 1,
                "bhajanId": seg.get("bhajanId") or "",
                "title": seg.get("title") or ("Bhajan %d" % (idx + 1)),
                "singerDisplay": seg.get("singerDisplay") or "",
                "singers": seg.get("singers") or [],
                "flags": seg.get("flags") or [],
                "fileId": fid,
                "fileName": w["file"],
                "start": w["start"],
                "end": w["end"],
                "duration": w.get("duration") or 0,
            })
            print("Uploaded clip %d/%d" % (idx + 1, len(written)))

        call_worker("result", {
            "jobId": job_id,
            "jobToken": job_token,
            "ok": True,
            "duration": res["total"],
            "cuts": res["cuts"],
            "envelope": res.get("envelope") or [],
            "clips": uploaded,
        })
        print("Job %s complete: %d clips pending admin review." % (job_id, len(uploaded)))


def main():
    job_id = os.environ.get("SPLIT_JOB_ID", "").strip()
    job_token = os.environ.get("SPLIT_JOB_TOKEN", "").strip()
    secret = os.environ.get("SPLIT_SECRET", "").strip()

    if job_id and job_token:
        r = call_worker("job", {"jobId": job_id, "jobToken": job_token})
        run_job(r["job"], job_token)
        return

    if not secret:
        print("No SPLIT_JOB_ID/SPLIT_JOB_TOKEN and no SPLIT_SECRET configured; nothing to do.")
        return

    processed = 0
    for _ in range(5):
        r = call_worker("next", {"secret": secret})
        job = r.get("job")
        tok = r.get("jobToken")
        if not job or not tok:
            break
        try:
            run_job(job, tok)
        except Exception as exc:
            try:
                call_worker("result", {"jobId": job["id"], "jobToken": tok, "ok": False, "error": str(exc)[:300]})
            except Exception:
                pass
            raise
        processed += 1
    print("Done. Processed %d queued job(s)." % processed)


if __name__ == "__main__":
    main()
