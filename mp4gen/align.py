"""Step 1: when is every word of the script spoken? ElevenLabs forced alignment (audio + text -> word times)."""
from __future__ import annotations

import difflib
import re

from .util import StepError, http, multipart, paragraphs

URL = "https://api.elevenlabs.io/v1/forced-alignment"


def _norm(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())


def run(audio: bytes, script: str, keys: dict) -> dict:
    if not keys.get("elevenlabs_api_key"):
        raise StepError("No ElevenLabs key: set it with Episode keys… in the app bar.")
    body, ct = multipart({"text": script}, {"file": ("audio.mp3", audio, "audio/mpeg")})
    try:
        r = http("POST", URL, {"xi-api-key": keys["elevenlabs_api_key"], "Content-Type": ct}, body, timeout=600)
    except StepError as e:
        if "forced_alignment" in str(e):
            raise StepError("The ElevenLabs key is missing the Forced Alignment permission. In ElevenLabs: Developers > API keys > "
                            "edit this key > turn on Forced Alignment (or make a key with it), then Retry.") from None
        raise
    spoken = [w for w in r.get("words", []) if w.get("text", "").strip()]
    if not spoken:
        raise StepError("ElevenLabs returned no word timings.")
    return words_on_script(script, spoken)


def words_on_script(script: str, spoken: list) -> dict:
    """Every script word with its paragraph and start/end time; words the aligner skipped get interpolated times."""
    paras = paragraphs(script)
    W = [{"t": t, "p": pi} for pi, p in enumerate(paras) for t in p.split()]
    S = [{"t": w["text"].strip(), "s": float(w["start"]), "e": float(w["end"])} for w in spoken]
    sm = difflib.SequenceMatcher(None, [_norm(w["t"]) for w in W], [_norm(w["t"]) for w in S], autojunk=False)
    for m in sm.get_matching_blocks():
        for k in range(m.size):
            W[m.a + k]["s"], W[m.a + k]["e"] = S[m.b + k]["s"], S[m.b + k]["e"]
    matched = sum("s" in w for w in W)
    i, n, end = 0, len(W), S[-1]["e"]
    while i < n:
        if "s" in W[i]:
            i += 1
            continue
        j = i
        while j < n and "s" not in W[j]:
            j += 1
        t0 = W[i - 1]["e"] if i else 0.0
        t1 = W[j]["s"] if j < n else end
        for k in range(i, j):
            W[k]["s"] = round(t0 + (t1 - t0) * (k - i) / (j - i), 3)
            W[k]["e"] = round(t0 + (t1 - t0) * (k - i + 1) / (j - i), 3)
        i = j
    return repair({"words": W, "paragraphs": paras, "duration": round(max(end, W[-1]["e"]) + 0.6, 2),
                   "matched": matched, "total": n})


def repair(a: dict) -> dict:
    """Fix a bad forced alignment (ElevenLabs sometimes stacks dozens of words on one instant and leaves long silent holes).

    Keep as anchors the longest run of words whose timing implies a believable speaking rate between neighbours
    (no faster than ~1.9x the clip's average, and no long stretch slower than ~0.35x), then spread every other word
    between its anchors by length. A good alignment comes back unchanged."""
    W, dur = a.get("words") or [], float(a.get("duration") or 0)
    n = len(W)
    if n < 3 or dur <= 0:
        return a
    avg = n / dur
    hi, lo = avg * 1.9, avg * 0.35
    cand = [k for k in range(n) if W[k]["e"] - W[k]["s"] >= 0.04]

    def ok(i, ti, j, tj):  # anchors i < j starting at ti, tj
        span, cnt = tj - ti, j - i
        if span <= 0:
            return False
        r = cnt / span
        if span < 1.5:  # a few neighbouring words: only rule out a pile-up
            return r <= 8
        return r <= hi and (span <= 4.0 or r >= lo)
    # longest chain of anchors, with a virtual start (index -1, 0 s) and end (index n, duration)
    pts = [(-1, 0.0, 0.0)] + [(k, W[k]["s"], W[k]["e"]) for k in cand]
    best, prev = [0] * len(pts), [-1] * len(pts)
    best[0] = 1
    for b in range(1, len(pts)):
        kb, sb, _ = pts[b]
        for c in range(b - 1, max(-1, b - 400), -1):
            if best[c] and best[c] + 1 > best[b] and ok(pts[c][0], pts[c][1], kb, sb):
                best[b], prev[b] = best[c] + 1, c
    end = max(range(len(pts)), key=lambda b: (best[b] if best[b] and ok(pts[b][0], pts[b][1], n, dur) else 0, -b))
    keep, b = set(), end
    while b > 0:
        keep.add(pts[b][0])
        b = prev[b]
    if len(keep) == len(cand) and all(W[k]["s"] >= W[k - 1]["s"] for k in range(1, n)):
        return a
    out = [dict(w) for w in W]
    i = 0
    while i < n:
        if i in keep:
            i += 1
            continue
        j = i
        while j < n and j not in keep:
            j += 1
        t0 = out[i - 1]["e"] if i else 0.0
        t1 = out[j]["s"] if j < n else dur - 0.6
        weights = [len(out[k]["t"]) + 2 for k in range(i, j)]
        tot, acc = sum(weights), 0
        for k, wgt in zip(range(i, j), weights):
            out[k]["s"] = round(t0 + (t1 - t0) * acc / tot, 3)
            acc += wgt
            out[k]["e"] = round(t0 + (t1 - t0) * acc / tot - 0.02, 3)
        i = j
    return dict(a, words=out, repaired=n - len(keep))


def find(words: list, phrase: str, after: float = 0.0):
    """Start time of the first place at or after `after` where the phrase is spoken (loose match), else None."""
    want = [_norm(x) for x in str(phrase or "").split() if _norm(x)][:8]
    if not want:
        return None
    toks = [_norm(w["t"]) for w in words]
    for k in range(len(words) - len(want) + 1):
        if words[k]["s"] + 1e-6 < after:
            continue
        if all(want[j] == toks[k + j] or (len(want[j]) > 3 and toks[k + j].startswith(want[j])) for j in range(len(want))):
            return words[k]["s"]
    # fall back to the longest matching prefix of the phrase
    for L in range(len(want) - 1, 1, -1):
        r = find(words, " ".join(want[:L]), after)
        if r is not None:
            return r
    return None
