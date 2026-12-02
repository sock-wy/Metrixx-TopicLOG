"""MP4 Maker inside Topic Log: an HTML page, a PDF, or an MP3 + script -> a narrated MP4.

Ported from the standalone Metrixx MP4 Maker. Runs from Apps > Generating MP4 (Source: HTML, PDF or MP3);
keys come from Topic Log (Episode keys...), and each video is a folder in Topic Log Data/videos/.

Pipeline (one folder per job: <date>_<name>/):
  1. capture   HTML -> screenshots (one per tab / screen), PDF -> one image per page,
               MP3 mode -> screenshots of an optional HTML/PDF, or plain title cards
  2. script    Claude writes an analysis script (with web search), one segment per image.
               MP3 mode: your own script is split across the images instead.
  3. review    you check / edit the script - nothing is paid for until step 4
  4. voice     ElevenLabs (Jim's voice) speaks each segment and returns word timings.
               MP3 mode: ElevenLabs Forced Alignment times your MP3 against the script.
  5. captions  word timings -> short caption lines (captions.srt)
  6. upload    images + audio -> Shotstack (cached in uploads.json)
  7. timeline  edit.json: images with fades, captions on a light-grey bar, top strip, audio
  8. render    Shotstack renders 1080p MP4 -> downloaded into the job folder

Command line:  python3 -m mp4gen.maker page.html --minutes 3 --yes   (keys from ~/.shotstack and the environment)
"""
from __future__ import annotations

import base64, datetime as dt, hashlib, http.client, json, mimetypes, os, pathlib, re, sys, time, traceback, uuid
import urllib.error, urllib.parse, urllib.request

try:  # Windows consoles: never crash on a character they cannot show
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass

BASE = pathlib.Path(__file__).resolve().parent
JOBS = BASE / "jobs"          # Topic Log sets this to Topic Log Data/videos with configure()
_KEYS_FN = None               # Topic Log passes its own key loader (Episode keys..., environment)


def configure(jobs_dir, keys_fn):
    global JOBS, _KEYS_FN
    JOBS, _KEYS_FN = pathlib.Path(jobs_dir), keys_fn
    JOBS.mkdir(parents=True, exist_ok=True)
W, H = 1920, 1080
WPM = 140                 # Jim's voice speaks about 140 words a minute
GAP = 0.45                # pause between segments (seconds)
MAX_SHOTS = 24


# ---------------------------------------------------------------- helpers
def keys() -> dict:
    if _KEYS_FN:
        k = dict(_KEYS_FN())
    else:  # command line outside the app: the Shotstack CLI's saved keys, then the environment
        k = {}
        try:
            from . import util
            k.update(util.load_keys())
        except Exception:
            pass
    for env, name in [("ANTHROPIC_API_KEY", "anthropic_api_key"), ("ELEVENLABS_API_KEY", "elevenlabs_api_key"),
                      ("ELEVENLABS_VOICE_ID", "elevenlabs_voice_id"), ("SHOTSTACK_API_KEY", "shotstack_api_key")]:
        if os.environ.get(env) and not k.get(name):
            k[name] = os.environ[env]
    k.setdefault("elevenlabs_voice_id", "i5jj4ehDgJyNlkzGL7yt")  # Jim Marzano's voice
    return k


def need(k, *names):
    miss = [n for n in names if not k.get(n)]
    if miss:
        raise StepError("Missing key: " + ", ".join(miss) + ". Add it with Episode keys... in the app bar.")


def rj(p, default=None):
    p = pathlib.Path(p)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def wj(p, obj):
    pathlib.Path(p).write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")


def log(job, msg, **state):
    s = rj(job / "job.json", {})
    s.setdefault("log", []).append(f"{dt.datetime.now():%H:%M:%S}  {msg}")
    s.update(state)
    wj(job / "job.json", s)
    print(msg, flush=True)


class StepError(Exception):
    pass


def http_json(method, url, body=None, headers=None, timeout=180):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise StepError(f"{url.split('/')[2]} answered {e.code}: {e.read().decode(errors='replace')[:400]}")


# ---------------------------------------------------------------- jobs
def new_job(name: str, mode: str, title: str = "") -> pathlib.Path:
    JOBS.mkdir(exist_ok=True)
    slug = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-")[:40] or "video"
    base = f"{dt.date.today().isoformat()}_{slug}"
    job, k = JOBS / base, 2
    while job.exists():
        job, k = JOBS / f"{base}_{k}", k + 1
    (job / "source").mkdir(parents=True)
    wj(job / "job.json", {"id": job.name, "mode": mode, "title": title or name, "status": "new", "log": [],
                          "created": dt.datetime.now().isoformat(timespec="seconds")})
    return job


# ---------------------------------------------------------------- 1. capture
def _browser(p):
    errs = []
    for ch in ("msedge", "chrome", None):
        try:
            return p.chromium.launch(channel=ch) if ch else p.chromium.launch()
        except Exception as e:  # browser not installed on this machine
            errs.append(f"{ch or 'chromium'}: {str(e).splitlines()[0]}")
    raise StepError("No browser for screenshots. Install Google Chrome / Microsoft Edge, or run: python3 -m playwright install chromium\n" + "\n".join(errs))


VISIBLE_TEXT_JS = """() => { const out=[]; const H=innerHeight;
 const w=document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
 while (w.nextNode()) { const t=w.currentNode.textContent.trim(); if(!t) continue;
   const el=w.currentNode.parentElement; if(!el) continue; const r=el.getBoundingClientRect();
   if (r.width<1||r.height<1||r.bottom<0||r.top>H) continue;
   const cs=getComputedStyle(el); if (cs.visibility==='hidden'||cs.display==='none') continue; out.push(t); }
 return out.join(' ').replace(/\\s+/g,' ').slice(0,1500); }"""


def capture_html(job, src: pathlib.Path) -> list:
    from playwright.sync_api import sync_playwright
    shots, seen = [], set()
    (job / "shots").mkdir(exist_ok=True)
    with sync_playwright() as p:
        b = _browser(p)
        pg = b.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1.5)
        pg.goto(src.resolve().as_uri(), wait_until="load")
        pg.wait_for_timeout(1500)
        tabs = pg.locator("[role=tab]")
        n = min(tabs.count(), 10)
        groups = [(i, (tabs.nth(i).inner_text() or f"Tab {i+1}").strip()) for i in range(n)] or [(None, "Page")]
        full_text = []
        top = 0
        if n:
            # first screen of the page (title area) once; each tab then starts at the tab bar
            top = int(pg.evaluate("(()=>{const t=document.querySelector('[role=tab]');const bar=t.closest('[role=tablist]')||t.parentElement;"
                                  "return Math.max(0, bar.getBoundingClientRect().top + scrollY - 8)})()"))
            if top > 200:
                pg.screenshot(path=str(job / "shots" / "s01.png"))
                text = pg.evaluate(VISIBLE_TEXT_JS)
                seen.add(text)
                shots.append({"id": "s01", "label": "Cover", "text": text})
        for ti, label in groups:
            if ti is not None:
                try:
                    tabs.nth(ti).click()
                    pg.wait_for_timeout(500)
                except Exception:
                    continue
            pg.evaluate("window.scrollTo(0,0)")
            pg.wait_for_timeout(200)
            full_text.append(f"## {label}\n" + pg.evaluate("document.body.innerText")[:20000])
            height = pg.evaluate("document.documentElement.scrollHeight")
            ys, y = [], (top if top > 200 else 0)
            while True:
                ys.append(min(y, max(0, height - 720)))
                if y + 720 >= height or len(ys) >= 6:
                    break
                y += 620
            for part, y in enumerate(dict.fromkeys(ys)):
                pg.evaluate(f"window.scrollTo(0,{y})")
                pg.wait_for_timeout(300)
                text = pg.evaluate(VISIBLE_TEXT_JS)
                if text in seen or len(shots) >= MAX_SHOTS:
                    continue
                seen.add(text)
                sid = f"s{len(shots)+1:02d}"
                pg.screenshot(path=str(job / "shots" / f"{sid}.png"))
                shots.append({"id": sid, "label": f"{label} · screen {part+1}", "text": text})
        b.close()
    (job / "document.txt").write_text("\n\n".join(full_text), encoding="utf-8")
    return shots


def capture_pdf(job, src: pathlib.Path) -> list:
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz  # older PyMuPDF
        except ImportError:
            raise StepError("PDF needs PyMuPDF: pip install pymupdf")
    from PIL import Image
    (job / "shots").mkdir(exist_ok=True)
    doc, shots, texts = fitz.open(src), [], []
    for i, page in enumerate(doc):
        if i >= MAX_SHOTS:
            break
        z = min(W / page.rect.width, H / page.rect.height)
        pix = page.get_pixmap(matrix=fitz.Matrix(z, z), alpha=False)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        canvas = Image.new("RGB", (W, H), "white")
        canvas.paste(img, ((W - img.width) // 2, (H - img.height) // 2))
        sid = f"s{i+1:02d}"
        canvas.save(job / "shots" / f"{sid}.png")
        t = re.sub(r"\s+", " ", page.get_text()).strip()
        texts.append(f"## Page {i+1}\n{page.get_text()}")
        shots.append({"id": sid, "label": f"Page {i+1}", "text": t[:1500]})
    (job / "document.txt").write_text("\n\n".join(texts), encoding="utf-8")
    return shots


def _font(size, bold=False):
    from PIL import ImageFont
    for f in (["arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"] if bold else ["arial.ttf", "Arial.ttf", "DejaVuSans.ttf"]):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def title_cards(job, title, segments) -> list:
    """Plain cards for MP3 mode when no HTML/PDF is given: title + the segment's first sentence."""
    from PIL import Image, ImageDraw
    import textwrap
    (job / "shots").mkdir(exist_ok=True)
    shots = []
    for i, seg in enumerate(segments):
        img = Image.new("RGB", (W, H), "#FBFAF8")
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, W, 120], fill="#292A2C")
        d.text((80, 38), "metrixx", font=_font(44, True), fill="#CE98D5")
        d.text((330, 48), title[:70], font=_font(34), fill="#F3F0F5")
        first = re.split(r"(?<=[.!?])\s", seg["text"].strip())[0]
        y = 330
        for line in textwrap.wrap(first, 38)[:5]:
            d.text((120, y), line, font=_font(72, True), fill="#292A2C")
            y += 96
        d.rectangle([120, 280, 260, 290], fill="#96519E")
        sid = f"s{i+1:02d}"
        img.save(job / "shots" / f"{sid}.png")
        shots.append({"id": sid, "label": f"Card {i+1}", "text": first})
        seg["shot"] = sid
    return shots


# ---------------------------------------------------------------- 2. script
RULES = """You write the narration for a short market video made from the images listed below.
Rules:
- Analysis, not a readout. Do not read tables or lists of numbers aloud. Each segment: the point first, then why, then what it means. Use at most three numbers in the whole script, and only when the number is the point (a key level, a record). Describe size in words instead ("the biggest move on the sheet", "about a normal day").
- Use what is unusual: a big move in a normally quiet market matters more than a big move in a jumpy one.
- Ground the story in current context: use web search for news around the document's date (what moved markets, why, what is scheduled next). Only state facts you found or that are in the document. Never contradict the document's figures.
- If the document says it is sample data, say so once at the start.
- Written to be spoken by a text-to-speech voice: short sentences, no markdown, no symbols. Spell out tickers and abbreviations as they should be read ("S and P 500", "A.I.", "zero D.T.E.").
- One segment per image you choose, in a sensible order. Use 6 to 14 segments. You may skip images. Each segment 1 to 5 sentences.
- Total length: {lo} to {hi} words. This is a hard limit; count before you answer.
- Last segment ends with: "This is education, not advice. Make your own play."
{notes}
Reply with only a JSON object, no prose before or after:
{{"title": "short video title", "segments": [{{"shot": "s01", "text": "..."}}]}}"""


def _claude(k, prompt, web=True, max_tokens=12000):
    need(k, "anthropic_api_key")
    body = {"model": k.get("claude_model", "claude-sonnet-5-5"), "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}]}
    if web:
        body["tools"] = [{"type": "web_search_20250305", "name": "web_search", "max_uses": 6}]
    hdr = {"x-api-key": k["anthropic_api_key"], "anthropic-version": "2023-06-01"}
    r = http_json("POST", "https://api.anthropic.com/v1/messages", body, hdr, timeout=300)
    for _ in range(4):  # long web searches pause; send the turn back to continue
        if r.get("stop_reason") != "pause_turn":
            break
        body["messages"] = body["messages"][:1] + [{"role": "assistant", "content": r["content"]}]
        r = http_json("POST", "https://api.anthropic.com/v1/messages", body, hdr, timeout=300)
    texts = [c.get("text", "") for c in r["content"] if c.get("type") == "text"]
    text = next((t for t in reversed(texts) if "{" in t), "".join(texts))
    if not text.strip():
        raise StepError(f"Claude stopped without a script (stop_reason={r.get('stop_reason')}). Try again.")
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise StepError("Claude did not return a script. Raw reply: " + text[:300])
    return json.loads(m.group(0))


def write_script(job, minutes=3.0, notes="", web=True, own_script=""):
    k = keys()
    shots = rj(job / "shots.json")
    doc = (job / "document.txt").read_text(encoding="utf-8")[:40000] if (job / "document.txt").exists() else ""
    listing = "\n".join(f"[{s['id']}] {s['label']}: {s['text'][:900]}" for s in shots)
    if own_script.strip():
        prompt = ("Split the narration below into segments and pick the best image for each, in order. "
                  "Copy the narration word for word: do not add, drop or change any words. Use 4 to 14 segments.\n"
                  'Reply with only JSON: {"title": "...", "segments": [{"shot": "s01", "text": "..."}]}\n\n'
                  f"IMAGES:\n{listing}\n\nNARRATION:\n{own_script.strip()}")
        out = _claude(k, prompt, web=False)
        norm = lambda s: re.sub(r"\W+", " ", s).lower().strip()
        if norm(" ".join(x["text"] for x in out["segments"])) != norm(own_script):
            out = {"title": out.get("title", ""), "segments": split_evenly(own_script, [s["id"] for s in shots])}
    else:
        note = f"- Extra instructions from the producer: {notes.strip()}" if notes.strip() else ""
        prompt = RULES.format(lo=int(minutes * WPM * 0.9), hi=int(minutes * WPM * 1.05), notes=note) + f"\n\nIMAGES:\n{listing}\n\nFULL DOCUMENT TEXT:\n{doc}"
        out = _claude(k, prompt, web=web)
        target = minutes * WPM
        words = sum(len(x.get("text", "").split()) for x in out["segments"])
        if words > target * 1.15:
            out = _claude(k, f"Shorten this narration to {int(target * 0.9)}-{int(target * 1.05)} words in total. Keep the same JSON shape, "
                          "the same shots and the closing line; cut whole sentences and numbers first. Reply with only the JSON.\n\n"
                          + json.dumps(out, ensure_ascii=False), web=False)
    ids = {s["id"] for s in shots}
    segs = [x for x in out["segments"] if x.get("text", "").strip()]
    for x in segs:
        if x.get("shot") not in ids:
            x["shot"] = shots[0]["id"]
    wj(job / "script.json", {"title": out.get("title") or rj(job / "job.json")["title"], "segments": segs})
    return segs


def split_evenly(text, shot_ids):
    sents = [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]
    n = max(1, min(len(shot_ids), len(sents)))
    per = len(sents) / n
    return [{"shot": shot_ids[i], "text": " ".join(sents[round(i * per):round((i + 1) * per)])} for i in range(n)]


# ---------------------------------------------------------------- 4. voice
def _words_from_chars(chars, starts, ends, offset=0.0):
    words, cur, ws, we = [], "", 0.0, 0.0
    for c, s, e in zip(chars, starts, ends):
        if c.isspace():
            if cur:
                words.append([cur, ws + offset, we + offset])
            cur = ""
            continue
        if not cur:
            ws = s
        cur += c
        we = e
    if cur:
        words.append([cur, ws + offset, we + offset])
    return words


def voice_tts(job):
    """HTML/PDF mode: one ElevenLabs call per segment, with character timings."""
    k = keys()
    need(k, "elevenlabs_api_key")
    sc = rj(job / "script.json")
    (job / "audio").mkdir(exist_ok=True)
    t, timing, words = 0.0, [], []
    for i, seg in enumerate(sc["segments"]):
        f = job / "audio" / f"seg{i+1:02d}.mp3"
        al = job / "audio" / f"seg{i+1:02d}.json"
        key = hashlib.sha1(seg["text"].encode()).hexdigest()
        cached = rj(al, {})
        if not (f.exists() and cached.get("text_sha") == key):
            body = {"text": seg["text"], "model_id": k.get("elevenlabs_model", "eleven_multilingual_v2"),
                    "voice_settings": {"stability": 0.5, "similarity_boost": 0.8, "style": 0.0, "use_speaker_boost": True}}
            r = http_json("POST", f"https://api.elevenlabs.io/v1/text-to-speech/{k['elevenlabs_voice_id']}/with-timestamps"
                          "?output_format=mp3_44100_128", body, {"xi-api-key": k["elevenlabs_api_key"]}, timeout=300)
            f.write_bytes(base64.b64decode(r["audio_base64"]))
            cached = {"text_sha": key, "alignment": r["alignment"]}
            wj(al, cached)
            log(job, f"voice {i+1}/{len(sc['segments'])}")
        a = cached["alignment"]
        dur = a["character_end_times_seconds"][-1] + 0.15
        timing.append({"i": i, "shot": seg["shot"], "start": round(t, 3), "dur": round(dur, 3), "audio": f.name})
        words += _words_from_chars(a["characters"], a["character_start_times_seconds"], a["character_end_times_seconds"], t)
        t += dur + GAP
    wj(job / "timing.json", {"total": round(t - GAP, 3), "segments": timing, "single_audio": None})
    wj(job / "words.json", words)


def _mp3_duration(path):
    try:
        from mutagen.mp3 import MP3
        return MP3(str(path)).info.length
    except ImportError:  # no mutagen: ffprobe if present, else 128 kbps estimate
        import shutil, subprocess
        if shutil.which("ffprobe"):
            out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                                 capture_output=True, text=True).stdout.strip()
            if out:
                return float(out)
        return pathlib.Path(path).stat().st_size * 8 / 128000


def _multipart(fields, files):
    bnd = uuid.uuid4().hex
    out = b""
    for k, v in fields.items():
        out += f'--{bnd}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    for k, (name, data, ctype) in files.items():
        out += f'--{bnd}\r\nContent-Disposition: form-data; name="{k}"; filename="{name}"\r\nContent-Type: {ctype}\r\n\r\n'.encode() + data + b"\r\n"
    return out + f"--{bnd}--\r\n".encode(), f"multipart/form-data; boundary={bnd}"


def voice_align(job):
    """MP3 mode: time the given MP3 against the script (ElevenLabs Forced Alignment), fall back to even pacing."""
    k = keys()
    sc = rj(job / "script.json")
    mp3 = next((job / "source").glob("*.mp3"))
    total = _mp3_duration(mp3)
    full = " ".join(s["text"] for s in sc["segments"])
    words = rj(job / "words.json")
    if not words:
        try:
            body, ctype = _multipart({"text": full}, {"file": (mp3.name, mp3.read_bytes(), "audio/mpeg")})
            req = urllib.request.Request("https://api.elevenlabs.io/v1/forced-alignment", data=body, method="POST",
                                         headers={"xi-api-key": k["elevenlabs_api_key"], "Content-Type": ctype})
            with urllib.request.urlopen(req, timeout=600) as r:
                res = json.load(r)
            words = [[w["text"], w["start"], w["end"]] for w in res["words"] if w["text"].strip()]
            log(job, f"forced alignment: {len(words)} words")
        except Exception as e:
            log(job, f"forced alignment not available ({str(e)[:120]}); captions use even pacing")
            toks = full.split()
            step = total / max(1, sum(len(w) + 1 for w in toks))
            t, words = 0.0, []
            for w in toks:
                words.append([w, t, t + len(w) * step])
                t += (len(w) + 1) * step
        wj(job / "words.json", words)
    # segment start = time of its first word
    timing, wi = [], 0
    for i, seg in enumerate(sc["segments"]):
        n = len(seg["text"].split())
        start = words[min(wi, len(words) - 1)][1] if words else 0
        timing.append({"i": i, "shot": seg["shot"], "start": round(0 if i == 0 else start, 3)})
        wi += n
    for i, t in enumerate(timing):
        t["dur"] = round((timing[i + 1]["start"] if i + 1 < len(timing) else total) - t["start"], 3)
    wj(job / "timing.json", {"total": round(total, 3), "segments": timing, "single_audio": mp3.name})


# ---------------------------------------------------------------- 5. captions
FIXES = [("S and P", "S&P"), ("A.I.", "AI"), ("zero D.T.E.", "0DTE"), ("D.T.E.", "DTE"), ("S.P.X.", "SPX"), ("N.D.X.", "NDX")]


def captions(job):
    words = rj(job / "words.json")
    cues, i = [], 0
    while i < len(words):
        j = i
        while j < len(words) and j - i < 8:
            j += 1
            if words[j - 1][0][-1:] in ".!?:":
                break
        txt = " ".join(w[0] for w in words[i:j])
        for a, b in FIXES:
            txt = txt.replace(a, b)
        cues.append([words[i][1], words[j - 1][2] + 0.15, txt])
        i = j
    for n in range(len(cues) - 1):
        cues[n][1] = min(cues[n][1], cues[n + 1][0] - 0.01)
    ts = lambda x: f"{int(x//3600):02}:{int(x%3600//60):02}:{x%60:06.3f}".replace(".", ",")
    (job / "captions.srt").write_text("\n".join(f"{n+1}\n{ts(a)} --> {ts(b)}\n{c}\n" for n, (a, b, c) in enumerate(cues)), encoding="utf-8")
    wj(job / "captions.json", cues)
    return cues


# ---------------------------------------------------------------- 6. upload
def _ss(k):
    need(k, "shotstack_api_key")
    return f"https://api.shotstack.io/{{api}}/{k.get('shotstack_env', 'v1')}", {"x-api-key": k["shotstack_api_key"]}


def upload(job, files):
    k = keys()
    base, hdr = _ss(k)
    cache = rj(job / "uploads.json", {})
    for f in files:
        h = hashlib.sha1(f.read_bytes()).hexdigest()
        if cache.get(f.name, {}).get("sha") == h and cache[f.name].get("src"):
            continue
        d = http_json("POST", base.format(api="ingest") + "/upload", None, hdr)["data"]
        u = urllib.parse.urlparse(d["attributes"]["url"])
        c = http.client.HTTPSConnection(u.netloc, timeout=300)
        data = f.read_bytes()
        c.putrequest("PUT", u.path + ("?" + u.query if u.query else ""), skip_accept_encoding=True)
        c.putheader("Content-Length", str(len(data)))
        c.endheaders()
        c.send(data)
        resp = c.getresponse()
        if resp.status >= 300:
            raise StepError(f"upload of {f.name} failed: {resp.status} {resp.read()[:200]}")
        cache[f.name] = {"sha": h, "id": d["id"]}
        wj(job / "uploads.json", cache)
    for name, v in cache.items():
        for _ in range(120):
            if v.get("src"):
                break
            a = http_json("GET", base.format(api="ingest") + f"/sources/{v['id']}", None, hdr)["data"]["attributes"]
            if a.get("status") == "ready":
                v["src"] = a["source"]
            elif a.get("status") == "failed":
                raise StepError(f"Shotstack could not ingest {name}")
            else:
                time.sleep(2)
    wj(job / "uploads.json", cache)
    log(job, f"uploaded {len(files)} files")
    return cache


# ---------------------------------------------------------------- 7. timeline
def timeline(job, up):
    tm, cues = rj(job / "timing.json"), rj(job / "captions.json")
    title = rj(job / "script.json").get("title") or rj(job / "job.json")["title"]
    segs, total = tm["segments"], tm["total"] + 1.0
    imgs = []
    for n, s in enumerate(segs):
        end = segs[n + 1]["start"] if n + 1 < len(segs) else total
        if imgs and segs[n - 1]["shot"] == s["shot"]:
            imgs[-1]["length"] = round(max(0.5, end - imgs[-1]["start"]), 3)
            continue
        c = {"asset": {"type": "image", "src": up[f"{s['shot']}.png"]["src"]}, "start": s["start"],
             "length": round(max(0.5, end - s["start"]), 3), "fit": "contain",
             "transition": {"in": "fade", "out": "fade"} if imgs else {"out": "fade"}}
        if not imgs:
            c["effect"] = "zoomInSlow"
        imgs.append(c)
    if tm["single_audio"]:
        audio = [{"asset": {"type": "audio", "src": up[tm["single_audio"]]["src"]}, "start": 0, "length": round(tm["total"], 3)}]
    else:
        audio = [{"asset": {"type": "audio", "src": up[s["audio"]]["src"]}, "start": s["start"], "length": s["dur"]} for s in segs]
    caps = [{"asset": {"type": "text", "text": c, "font": {"family": "Open Sans", "color": "#000000", "size": 42, "weight": 700},
                       "background": {"color": "#E6E6E6", "opacity": 0.9, "padding": 16, "borderRadius": 10},
                       "alignment": {"horizontal": "center", "vertical": "center"}, "width": 1500, "height": 90},
             "start": round(a, 3), "length": round(max(0.3, b - a), 3), "position": "bottom", "offset": {"y": 0.04}}
            for a, b, c in cues]
    strip = [{"asset": {"type": "text", "text": f"metrixx · {title} · education, not advice",
                        "font": {"family": "Open Sans", "color": "#F3F0F5", "size": 20},
                        "background": {"color": "#96519E", "opacity": 0.92, "padding": 10, "borderRadius": 8},
                        "alignment": {"horizontal": "right", "vertical": "center"}, "width": 900, "height": 50},
              "start": 0, "length": round(total, 3), "position": "topRight", "offset": {"x": -0.01, "y": -0.012}}]
    edit = {"timeline": {"background": "#FBFAF8", "tracks": [{"clips": caps}, {"clips": strip}, {"clips": imgs}, {"clips": audio}]},
            "output": {"format": "mp4", "resolution": "1080", "fps": 30}}
    wj(job / "edit.json", edit)
    return edit


# ---------------------------------------------------------------- 8. render
def render(job, edit):
    k = keys()
    base, hdr = _ss(k)
    rid = http_json("POST", base.format(api="edit") + "/render", edit, hdr)["response"]["id"]
    log(job, f"Shotstack render {rid} started", render_id=rid)
    for _ in range(400):
        r = http_json("GET", base.format(api="edit") + f"/render/{rid}", None, hdr)["response"]
        if r["status"] == "done":
            out = job / (re.sub(r"[^A-Za-z0-9]+", "-", job.name).strip("-") + ".mp4")
            urllib.request.urlretrieve(r["url"], out)
            return out
        if r["status"] == "failed":
            raise StepError("Shotstack render failed: " + str(r.get("error")))
        time.sleep(4)
    raise StepError("Render took longer than 25 minutes; check the Shotstack dashboard")


# ---------------------------------------------------------------- orchestration
def prepare(job, minutes=3.0, notes="", web=True):
    """Steps 1-2, then stop for review."""
    try:
        s = rj(job / "job.json")
        mode = s["mode"]
        src = [p for p in (job / "source").iterdir()]
        log(job, "capturing images", status="capturing")
        main = next((p for p in src if p.suffix.lower() in (".html", ".htm", ".pdf") and not p.stem.startswith("visual")), None)
        visual = next((p for p in src if p.stem.startswith("visual")), None)
        script_txt = (job / "source" / "script.txt").read_text(encoding="utf-8") if (job / "source" / "script.txt").exists() else ""
        if mode == "mp3":
            vis = visual or main
            if vis:
                shots = capture_html(job, vis) if vis.suffix.lower() in (".html", ".htm") else capture_pdf(job, vis)
                wj(job / "shots.json", shots)
                log(job, f"{len(shots)} images; splitting your script across them", status="writing")
                write_script(job, own_script=script_txt)
            else:
                segs = split_evenly(script_txt, [f"s{i+1:02d}" for i in range(max(1, min(12, len(re.split(r'(?<=[.!?])\s+', script_txt)) // 3)))])
                shots = title_cards(job, s["title"], segs)
                wj(job / "shots.json", shots)
                wj(job / "script.json", {"title": s["title"], "segments": segs})
        else:
            shots = capture_html(job, main) if main.suffix.lower() in (".html", ".htm") else capture_pdf(job, main)
            wj(job / "shots.json", shots)
            log(job, f"{len(shots)} images; Claude is writing the script" + (" (with web search)" if web else ""), status="writing")
            write_script(job, minutes=minutes, notes=notes, web=web, own_script=script_txt)
        n = len(rj(job / "script.json")["segments"])
        words = sum(len(x["text"].split()) for x in rj(job / "script.json")["segments"])
        log(job, f"script ready: {n} segments, {words} words (about {words / WPM:.1f} min). Review it, then make the video.", status="review")
    except Exception as e:
        log(job, "ERROR: " + str(e), status="error", error=str(e), trace=traceback.format_exc()[-2000:])


def make_video(job):
    """Steps 4-8."""
    try:
        s = rj(job / "job.json")
        log(job, "voice", status="rendering")
        if s["mode"] == "mp3":
            voice_align(job)
        else:
            voice_tts(job)
        captions(job)
        tm = rj(job / "timing.json")
        files = sorted((job / "shots").glob("*.png"))
        used = {x["shot"] for x in tm["segments"]}
        files = [f for f in files if f.stem in used]
        files += [job / "source" / tm["single_audio"]] if tm["single_audio"] else [job / "audio" / x["audio"] for x in tm["segments"]]
        up = upload(job, files)
        edit = timeline(job, up)
        out = render(job, edit)
        log(job, f"done: {out.name} ({tm['total'] / 60:.1f} min)", status="done", video=out.name)
        return out
    except Exception as e:
        log(job, "ERROR: " + str(e), status="error", error=str(e), trace=traceback.format_exc()[-2000:])


def start_job(path: pathlib.Path, script_path=None, visual_path=None, title=""):
    ext = path.suffix.lower()
    mode = "mp3" if ext == ".mp3" else ("pdf" if ext == ".pdf" else "html")
    job = new_job(title or path.stem, mode, title)
    (job / "source" / path.name).write_bytes(path.read_bytes())
    if script_path:
        (job / "source" / "script.txt").write_text(pathlib.Path(script_path).read_text(encoding="utf-8"), encoding="utf-8")
    if visual_path:
        v = pathlib.Path(visual_path)
        (job / "source" / ("visual" + v.suffix.lower())).write_bytes(v.read_bytes())
    return job


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Topic Log MP4 Maker: HTML / PDF / MP3+script -> MP4")
    ap.add_argument("file")
    ap.add_argument("--script", help="script text file (required for MP3; optional for HTML/PDF to use your own words)")
    ap.add_argument("--visual", help="MP3 mode: HTML or PDF to show on screen")
    ap.add_argument("--minutes", type=float, default=3.0)
    ap.add_argument("--notes", default="")
    ap.add_argument("--title", default="")
    ap.add_argument("--no-web", action="store_true")
    ap.add_argument("--yes", action="store_true", help="render without stopping for review")
    a = ap.parse_args()
    if a.file.lower().endswith(".mp3") and not a.script:
        sys.exit("MP3 mode needs --script")
    job = start_job(pathlib.Path(a.file), a.script, a.visual, a.title)
    print("job folder:", job)
    prepare(job, a.minutes, a.notes, not a.no_web)
    if rj(job / "job.json")["status"] != "review":
        sys.exit(1)
    if not a.yes:
        input(f"Review/edit {job / 'script.json'} then press Enter to render (uses Shotstack credits)... ")
    sys.exit(0 if make_video(job) else 1)
