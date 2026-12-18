#!/usr/bin/env python3
"""Split a Thursday bhajan session recording into one faded clip per bhajan.

Usage:
  split_recording.py RECORDING --n N [--date 17.12.2026] [--list list.json] [--out DIR] [--min-len 60]
  split_recording.py RECORDING --cuts 201.85,457.80,... [--date 17.12.2026] [--list list.json] [--out DIR]

N = number of sung bhajans in the recording (excluding Swami's bhajan and prayers).
Every split clip gets a gentle fade: 1.0 s in at the start, 1.5 s out at the end (ffmpeg afade).
Only free tools are used: ffmpeg + numpy.
"""
import argparse, json, os, re, subprocess, sys, unicodedata
import numpy as np

SR = 16000
HOP = 0.05          # envelope frame, seconds
FADE_IN_S = 1.0
FADE_OUT_S = 1.5


def decode(path, sr=SR):
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"],
                       capture_output=True, check=True)
    return np.frombuffer(p.stdout, dtype="<f4")


def envelope_db(x, hop_s=HOP, sr=SR):
    hop = int(hop_s * sr)
    n = len(x) // hop
    rms = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(1) + 1e-12)
    return 20 * np.log10(rms)


def median_filter(a, k):
    if k <= 1:
        return a
    pad = k // 2
    ap = np.pad(a, pad, mode="edge")
    return np.median(np.lib.stride_tricks.sliding_window_view(ap, 2 * pad + 1), axis=1)


def box(a, k):
    if k <= 1:
        return a
    ker = np.ones(k) / k
    return np.convolve(np.pad(a, (k // 2, k - 1 - k // 2), mode="edge"), ker, mode="valid")


def envelope_strip(sm, floor, loud, bins=240):
    """Compact 0..100 loudness strip for the admin waveform preview."""
    if len(sm) == 0:
        return []
    span = max(loud - floor, 6.0)
    idx = np.linspace(0, len(sm), bins + 1, dtype=int)
    vals = []
    for i in range(bins):
        seg = sm[idx[i]:max(idx[i] + 1, idx[i + 1])]
        v = float(np.mean(seg)) if len(seg) else floor
        norm = (v - floor) / (span * 1.15)
        vals.append(int(np.clip(round(norm * 100), 0, 100)))
    return vals


def find_candidates(db, hop_s=HOP):
    """Return candidate gaps: list of dicts with start, end (s), centre, features."""
    sm = box(median_filter(db, 5), 5)
    loud = float(np.percentile(sm, 60))
    floor = float(np.percentile(sm, 2))
    thr = loud - 0.45 * (loud - floor)
    thr = min(thr, loud - 6.0)
    quiet = sm < thr
    bridge = int(0.4 / hop_s)
    q = quiet.copy()
    d = np.diff(np.concatenate([[1], q.astype(np.int8), [1]]))
    fs = np.where(d == -1)[0]; fe = np.where(d == 1)[0]
    for a, b in zip(fs, fe):
        if a > 0 and b < len(q) and b - a <= bridge:
            q[a:b] = True
    d = np.diff(np.concatenate([[0], q.astype(np.int8), [0]]))
    s = np.where(d == 1)[0]; e = np.where(d == -1)[0]
    cands = []
    for a, b in zip(s, e):
        dur = (b - a) * hop_s
        if dur < 0.3:
            continue
        seg = sm[a:b]
        depth = loud - float(np.mean(np.sort(seg)[:max(1, len(seg) // 3)]))
        k = max(1, len(seg) // 4)
        j = int(np.argmin(box(seg, k)))
        centre = (a + j) * hop_s
        cands.append({"start": a * hop_s, "end": b * hop_s, "centre": centre, "dur": dur,
                      "depth": depth, "min_db": float(seg.min())})
    return cands, {"loud": loud, "floor": floor, "thr": thr, "smooth": sm}


def score_candidates(cands, info):
    loud, floor = info["loud"], info["floor"]
    span = max(loud - floor, 6.0)
    for c in cands:
        d = min(c["dur"], 6.0) / 6.0
        q = np.clip(c["depth"] / span, 0, 1.5)
        c["score"] = float((0.35 + 0.65 * d) * (0.25 + q))
    return cands


def pick(cands, n_cuts, total, min_len, edge=20.0):
    cs = [c for c in cands if edge <= c["centre"] <= total - edge]
    cs.sort(key=lambda c: c["centre"])
    m = len(cs)
    if n_cuts <= 0:
        return [], 0.0, cs
    NEG = -1e9
    dp = np.full((n_cuts + 1, m), NEG)
    bk = np.full((n_cuts + 1, m), -1, dtype=int)
    for i, c in enumerate(cs):
        if c["centre"] >= min_len:
            dp[1][i] = c["score"]
    for k in range(2, n_cuts + 1):
        best_prev, best_j = NEG, -1
        ptr = 0
        for i, c in enumerate(cs):
            while ptr < i and cs[ptr]["centre"] <= c["centre"] - min_len:
                if dp[k - 1][ptr] > best_prev:
                    best_prev, best_j = dp[k - 1][ptr], ptr
                ptr += 1
            if best_prev > NEG / 2:
                dp[k][i] = best_prev + c["score"]; bk[k][i] = best_j
    ends = [i for i, c in enumerate(cs) if total - c["centre"] >= min_len and dp[n_cuts][i] > NEG / 2]
    if not ends:
        return None, None, cs
    i = max(ends, key=lambda i: dp[n_cuts][i])
    total_score = float(dp[n_cuts][i])
    chosen = []
    k = n_cuts
    while i >= 0 and k >= 1:
        chosen.append(i); i = bk[k][i]; k -= 1
    chosen = sorted(chosen)
    return [cs[i] for i in chosen], total_score, cs


def confidences(chosen, all_cs, total_score, n_cuts, total, min_len):
    out = []
    best_score = max(c["score"] for c in all_cs) if all_cs else 1.0
    for c in chosen:
        rest = [x for x in all_cs if x is not c]
        alt = pick(rest, n_cuts, total, min_len)
        if alt[0] is None:
            margin = 1.0
            replacement = None
        else:
            margin = (total_score - alt[1]) / max(c["score"], 1e-6)
            old = {round(x["centre"], 3) for x in chosen}
            new = [x for x in alt[0] if round(x["centre"], 3) not in old]
            replacement = new[0]["centre"] if new else None
        quality = min(1.0, c["score"] / max(best_score, 1e-6))
        conf = float(np.clip(0.6 * np.clip(margin, 0, 1) + 0.4 * quality, 0, 1))
        out.append({"confidence": round(conf, 3), "margin": round(float(margin), 3),
                    "quality": round(float(quality), 3),
                    "alternative": None if replacement is None else round(replacement, 2)})
    return out


def analyse(path, n, min_len=60.0, x=None):
    if x is None:
        x = decode(path)
    total = len(x) / SR
    db = envelope_db(x)
    cands, info = find_candidates(db)
    cands = score_candidates(cands, info)
    strip = envelope_strip(info["smooth"], info["floor"], info["loud"])
    if n <= 1:
        return {"ok": True, "total": round(total, 2), "n": max(1, n), "cuts": [],
                "envelope": strip,
                "levels": {k: round(info[k], 1) for k in ("loud", "floor", "thr")}}
    res = pick(cands, n - 1, total, min_len)
    if res[0] is None:
        return {"ok": False, "error": "not enough gaps for N=%d with min length %ss" % (n, min_len),
                "total": round(total, 2), "envelope": strip}
    chosen, total_score, all_cs = res
    conf = confidences(chosen, all_cs, total_score, n - 1, total, min_len)
    cuts = []
    for c, cf in zip(chosen, conf):
        cuts.append({"time": round(c["centre"], 2), "gap_start": round(c["start"], 2), "gap_end": round(c["end"], 2),
                     "gap_len": round(c["dur"], 2), "score": round(c["score"], 3), **cf})
    return {"ok": True, "total": round(total, 2), "n": n, "cuts": cuts,
            "envelope": strip,
            "levels": {k: round(info[k], 1) for k in ("loud", "floor", "thr")}}


def analyse_manual(path, cut_times):
    x = decode(path)
    total = len(x) / SR
    db = envelope_db(x)
    _, info = find_candidates(db)
    strip = envelope_strip(info["smooth"], info["floor"], info["loud"])
    clean = sorted({round(float(t), 2) for t in cut_times if 0.5 < float(t) < total - 0.5})
    cuts = [{"time": t, "gap_start": t, "gap_end": t, "gap_len": 0.0, "score": 1.0,
             "confidence": 1.0, "margin": 1.0, "quality": 1.0, "alternative": None, "manual": True}
            for t in clean]
    return {"ok": True, "total": round(total, 2), "n": len(cuts) + 1, "cuts": cuts,
            "envelope": strip,
            "levels": {k: round(info[k], 1) for k in ("loud", "floor", "thr")}}


# ---------------- naming ----------------
BAD = r'[\\/:*?"<>|\x00-\x1f]'


def safe(s, maxlen=80):
    s = unicodedata.normalize("NFC", str(s))
    s = s.replace("...", " ").replace("\u2026", " ")
    s = re.sub(BAD, " ", s)
    s = s.replace("&", " & ")
    s = re.sub(r"\s+", " ", s).strip(" .-")
    return s[:maxlen].strip(" .-")


def clip_name(singers, title, date_ddmmyyyy, taken=None, ext=".m4a"):
    who = " & ".join(safe(s, 40) for s in singers if s) if singers else "Unknown singer"
    base = "%s - %s - %s" % (who, safe(title), date_ddmmyyyy)
    while len((base + ext).encode("utf-8")) > 195 and len(base) > 20:
        base = base[:-1].rstrip(" .-")
    name = base + ext
    k = 2
    while taken is not None and name.lower() in taken:
        name = "%s (%d)%s" % (base, k, ext); k += 1
    if taken is not None:
        taken.add(name.lower())
    return name


def media_duration(src):
    return float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src],
        capture_output=True, text=True, check=True).stdout.strip())


def cut_clips(src, cuts, segments, outdir, date, ext=".m4a", fade_in=FADE_IN_S, fade_out=FADE_OUT_S):
    """Cut clips with gentle fade-in (1.0 s) and fade-out (1.5 s) using ffmpeg afade."""
    os.makedirs(outdir, exist_ok=True)
    dur = media_duration(src)
    bounds = [0.0] + [float(c["time"]) for c in cuts] + [dur]
    taken, written = set(), []
    for i in range(len(bounds) - 1):
        a, b = bounds[i], bounds[i + 1]
        clip_dur = max(0.0, b - a)
        seg = segments[i] if segments and i < len(segments) else None
        if seg and seg.get("skip"):
            written.append({"index": i + 1, "start": round(a, 2), "end": round(b, 2),
                            "skipped": True, "why": seg.get("why", "")})
            continue
        if seg:
            name = clip_name(seg.get("singers"), seg.get("title", "Bhajan %d" % (i + 1)), date, taken, ext)
        else:
            name = clip_name([], "Bhajan %d" % (i + 1), date, taken, ext)
        dst = os.path.join(outdir, name)
        fi = min(fade_in, clip_dur / 3.0) if clip_dur > 0.3 else 0.0
        fo = min(fade_out, clip_dur / 3.0) if clip_dur > 0.3 else 0.0
        filters = []
        if fi > 0.05:
            filters.append("afade=t=in:st=0:d=%.3f" % fi)
        if fo > 0.05:
            st_out = max(0.0, clip_dur - fo)
            filters.append("afade=t=out:st=%.3f:d=%.3f" % (st_out, fo))
        cmd = ["ffmpeg", "-v", "error", "-y", "-ss", "%.3f" % a, "-t", "%.3f" % clip_dur, "-i", src]
        if filters:
            cmd += ["-af", ",".join(filters)]
        cmd += ["-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", dst]
        subprocess.run(cmd, check=True)
        written.append({"index": i + 1, "start": round(a, 2), "end": round(b, 2),
                        "duration": round(clip_dur, 2), "file": name,
                        "fade_in": round(fi, 2), "fade_out": round(fo, 2)})
    return written


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("recording")
    ap.add_argument("--n", type=int, default=0)
    ap.add_argument("--cuts", default="", help="Comma-separated manual cut times in seconds")
    ap.add_argument("--min-len", type=float, default=60.0)
    ap.add_argument("--date", default="")
    ap.add_argument("--list", default="", help="JSON list of segments in recording order")
    ap.add_argument("--out", default="")
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    if a.cuts:
        times = [float(x) for x in a.cuts.split(",") if x.strip()]
        r = analyse_manual(a.recording, times)
    else:
        if a.n <= 0:
            ap.error("either --n or --cuts is required")
        r = analyse(a.recording, a.n, a.min_len)
    if r["ok"] and a.out:
        segs = json.load(open(a.list)) if a.list else None
        r["clips"] = cut_clips(a.recording, r["cuts"], segs, a.out, a.date)
    txt = json.dumps(r, indent=1, default=float)
    if a.json:
        open(a.json, "w").write(txt)
    print(txt)


if __name__ == "__main__":
    main()
