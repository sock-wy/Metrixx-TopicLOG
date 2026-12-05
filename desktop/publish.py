"""Publish info for any MYCAST recording: summary, episode title (<= 25 characters) and description (<= 40 characters).

Used by both Apps tools (Episode and Generating MP4). The text comes from the script when there is one; an MP3 or
MP4 from somewhere else is transcribed first with ElevenLabs speech-to-text. Claude (Sonnet) acts as co-editor and
co-producer: it reads the transcript, summarizes it and writes the Supercast fields.

meta(text, keys)            -> {"summary", "title", "description", "at", "chars": {...}}
transcribe(data, name, keys) -> transcript text
"""
from __future__ import annotations

import datetime as dt
import json
import re
import urllib.error
import urllib.request
import uuid

TITLE_MAX = 25
DESC_MAX = 40
MODEL = "claude-sonnet-5-5"

PROMPT = f"""You are co-editor and co-producer of MYCAST, Metrixx's short market podcast and video series.
Read the transcript and return ONLY a JSON object:
{{"summary": "...", "title": "...", "description": "..."}}

summary: 2 to 4 plain sentences on what the episode covers: the topic, the main facts and numbers, the takeaway.
title: the episode title, {TITLE_MAX} characters or fewer including spaces. Lead with the ticker or subject. No quotes,
  no emoji, no trailing period.
description: one line, {DESC_MAX} characters or fewer including spaces, saying what the listener learns. No emoji.

Rules: count characters carefully; stay strictly within the limits. Education and information only: never tell
anyone to buy, sell or hold. Use only facts that are in the transcript."""


def _now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _post(url, data, headers, timeout):
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        msg = e.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"HTTP {e.code}: {msg}") from None


def _fit(s, limit):
    s = re.sub(r"\s+", " ", str(s or "")).strip().strip('"').rstrip(".")
    if len(s) <= limit:
        return s
    cut = s[:limit + 1].rsplit(" ", 1)[0].rstrip(",;:-–— ")
    return (cut if len(cut) >= limit * 0.6 else s[:limit]).strip()


def _ask(text, keys, extra=None):
    if not keys.get("anthropic_api_key"):
        raise RuntimeError("No Anthropic key. Add it with Keys… in the app bar.")
    msgs = [{"role": "user", "content": "Transcript:\n\n" + text[:60000]}]
    if extra:
        msgs += extra
    body = {"model": MODEL, "max_tokens": 4000, "system": PROMPT, "messages": msgs}
    headers = {"Content-Type": "application/json", "x-api-key": keys["anthropic_api_key"], "anthropic-version": "2023-06-01"}
    last = ""
    for _ in range(3):  # an answer without the JSON (rare) is simply asked again
        data = _post("https://api.anthropic.com/v1/messages", json.dumps(body).encode(), headers, 120)
        out = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        m = re.search(r"\{.*\}", out, re.S)
        if m:
            try:
                return json.loads(m.group(0)), out
            except ValueError:
                pass
        last = f"stop: {data.get('stop_reason')}; got: {out[:120]!r}"
    raise RuntimeError(f"Claude did not return the expected JSON ({last}). Try again.")


def meta(text, keys):
    text = (text or "").strip()
    if len(text) < 40:
        raise RuntimeError("Not enough text to summarize: the script or transcript is empty.")
    out, raw = _ask(text, keys)
    t, d = str(out.get("title") or ""), str(out.get("description") or "")
    if len(t) > TITLE_MAX or len(d) > DESC_MAX:  # one retry with the counts, then trim at a word boundary
        fix = (f"Your title has {len(t)} characters (max {TITLE_MAX}) and your description has {len(d)} (max {DESC_MAX}). "
               "Shorten whichever is over the limit and return the full JSON again.")
        try:
            out, _ = _ask(text, keys, [{"role": "assistant", "content": raw}, {"role": "user", "content": fix}])
        except Exception:
            pass
    res = {"summary": re.sub(r"\s+", " ", str(out.get("summary") or "")).strip(),
           "title": _fit(out.get("title"), TITLE_MAX), "description": _fit(out.get("description"), DESC_MAX), "at": _now()}
    return check(res)


def check(m):
    """Adds the character counts; used after Claude writes the fields and after a person edits them."""
    m = dict(m or {})
    m["title"], m["description"] = str(m.get("title") or "").strip(), str(m.get("description") or "").strip()
    m["chars"] = {"title": len(m["title"]), "description": len(m["description"]), "title_max": TITLE_MAX, "description_max": DESC_MAX}
    m["ok"] = 0 < len(m["title"]) <= TITLE_MAX and 0 < len(m["description"]) <= DESC_MAX
    return m


def transcribe(data: bytes, name: str, keys) -> str:
    """ElevenLabs speech-to-text (Scribe). Takes MP3, M4A, WAV or MP4 as uploaded."""
    key = keys.get("elevenlabs_api_key")
    if not key:
        raise RuntimeError("No ElevenLabs key: it is needed to transcribe a recording. Add it with Keys… in the app bar.")
    if len(data) < 1000:
        raise RuntimeError("The file is empty.")
    b = uuid.uuid4().hex
    ctype = "video/mp4" if name.lower().endswith((".mp4", ".mov", ".m4v")) else "audio/mpeg"
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"model_id\"\r\n\r\nscribe_v1\r\n"
            f"--{b}\r\nContent-Disposition: form-data; name=\"tag_audio_events\"\r\n\r\nfalse\r\n"
            f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{re.sub(r'[^A-Za-z0-9._-]', '_', name)}\"\r\n"
            f"Content-Type: {ctype}\r\n\r\n").encode() + data + f"\r\n--{b}--\r\n".encode()
    out = _post("https://api.elevenlabs.io/v1/speech-to-text", body,
                {"xi-api-key": key, "Content-Type": f"multipart/form-data; boundary={b}"}, 900)
    text = str(out.get("text") or "").strip()
    if not text:
        raise RuntimeError("The transcription came back empty (no speech found?).")
    return text
