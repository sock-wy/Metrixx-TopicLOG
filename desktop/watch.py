"""Viewing pages for finished MP4s: one HTML page per video, with a share link that works without the Topic Log password.

/watch/<kind>/<name>?k=<token>          the page        (kind c = chart video from an episode, n = MP4 Maker video)
/watch/<kind>/<name>/video?k=<token>    the MP4 it plays
The token is an HMAC of kind/name with a secret kept in the settings file, so a link can't be guessed from another one.
Changing share_secret in the settings file turns every link off at once.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import pathlib
import re
import secrets

_ctx = {}


def init(settings_file: pathlib.Path, dirs: dict):
    """dirs: {"c": <episodes video root>, "n": <MP4 Maker root>} (callables, the data folder can move)."""
    _ctx.update(settings=settings_file, dirs=dirs)


def _secret() -> str:
    f = _ctx["settings"]
    try:
        raw = json.loads(f.read_text())
    except Exception:
        raw = {}
    if not raw.get("share_secret"):
        raw["share_secret"] = secrets.token_hex(16)
        f.write_text(json.dumps(raw, indent=1))
    return raw["share_secret"]


def token(kind: str, name: str) -> str:
    return hmac.new(_secret().encode(), f"{kind}/{name}".encode(), hashlib.sha256).hexdigest()[:24]


def ok(kind: str, name: str, tok: str) -> bool:
    return bool(tok) and hmac.compare_digest(token(kind, name), tok)


def _rj(p):
    try:
        return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None


def info(kind: str, name: str) -> dict:
    """Everything the page shows. Raises ValueError if there is no finished video."""
    name = pathlib.Path(str(name or "")).name
    root = _ctx["dirs"].get(kind)
    if not root or not name:
        raise ValueError("No such video")
    d = root() / name
    st = _rj(d / "job.json") or {}
    if not st.get("video") or not (d / st["video"]).is_file():
        raise ValueError("This video is not finished yet.")
    pub = _rj(d / "publish.json") or {}
    chapters, script = [], ""
    if kind == "c":
        chapters = [{"t": s.get("start") or 0, "label": s.get("kicker") or s.get("type")} for s in st.get("scenes") or [] if s.get("type") not in ("signoff",)]
        try:
            script = (d / "script.md").read_text(encoding="utf-8")
        except OSError:
            pass
        script = re.sub(r"^#+\s*", "", script, flags=re.M)
    else:
        sc = _rj(d / "script.json") or {}
        script = "\n\n".join(s.get("text", "") for s in sc.get("segments") or [])
    date = (name[:10] if re.match(r"\d{4}-\d{2}-\d{2}", name) else (st.get("created") or "")[:10])
    return {"kind": kind, "name": name, "file": d / st["video"], "title": pub.get("title") or st.get("title") or name,
            "description": pub.get("description") or "", "summary": pub.get("summary") or "", "date": date,
            "chapters": chapters, "script": script.strip()}


def page(i: dict, video_url: str, page_url: str = "") -> str:
    e = html.escape
    paras = "".join(f"<p>{e(p.strip())}</p>" for p in re.split(r"\n\s*\n", i["script"]) if p.strip())
    mm = lambda t: f"{int(t) // 60}:{int(t) % 60:02d}"  # noqa: E731
    chap = "".join(f'<li><button type="button" data-t="{float(c["t"]):.2f}"><span>{mm(c["t"])}</span>{e(str(c["label"]))}</button></li>' for c in i["chapters"])
    desc = i["description"] or i["summary"].split("\n")[0] if (i["description"] or i["summary"]) else ""
    og = f'<meta property="og:title" content="{e(i["title"])}"><meta property="og:description" content="{e(desc)}"><meta property="og:type" content="video.other"><meta property="og:video" content="{e(video_url)}">'
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(i["title"])} · MYCAST</title>{og}{f'<link rel="canonical" href="{e(page_url)}">' if page_url else ''}
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,500&family=Inter:wght@400;500;600&display=swap">
<style>
:root{{color-scheme:dark;--bg:#18191B;--panel:#222326;--ink:#F3F0F5;--mut:#A9A7B0;--rule:#36373C;--plum:#96519E;--plum2:#CE98D5;--gold:#E8B84B}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 Inter,system-ui,sans-serif}}
header{{display:flex;align-items:center;gap:12px;padding:14px clamp(16px,4vw,40px);border-bottom:1px solid var(--rule)}}
header b{{font-family:Newsreader,Georgia,serif;font-size:22px;font-weight:500}}header span{{color:var(--mut);font-size:13px;letter-spacing:.12em;text-transform:uppercase}}
.dot{{width:22px;height:22px;border-radius:50%;background:radial-gradient(circle at 35% 35%,#CE98D5,#96519E 55%,#3a2140)}}
main{{max-width:1100px;margin:0 auto;padding:28px clamp(16px,4vw,40px) 60px}}
.when{{color:var(--plum2);font-size:13px;font-weight:600;margin:0}}
h1{{font-family:Newsreader,Georgia,serif;font-weight:500;font-size:clamp(30px,4.5vw,46px);line-height:1.08;margin:4px 0 10px;letter-spacing:-.01em}}
.desc{{color:#D4D1DA;font-size:18px;margin:0 0 22px;max-width:70ch}}
video{{display:block;width:100%;aspect-ratio:16/9;background:#000;border-radius:14px;box-shadow:0 30px 70px -35px #000}}
.grid{{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:28px;margin-top:28px}}
h2{{font-size:13px;font-weight:600;color:var(--mut);margin:0 0 10px}}
.script p{{margin:0 0 14px;color:#DAD7DF;max-width:68ch}}
ol{{list-style:none;margin:0;padding:0;display:grid;gap:4px}}
ol button{{width:100%;display:flex;gap:12px;text-align:left;font:inherit;font-size:14px;color:var(--ink);background:var(--panel);border:1px solid var(--rule);border-radius:9px;padding:9px 12px;cursor:pointer;min-height:44px;align-items:center}}
ol button:hover,ol button.on{{border-color:var(--plum2)}}ol button span{{color:var(--gold);font-variant-numeric:tabular-nums;min-width:3ch}}
.dl{{display:inline-block;margin-top:14px;color:var(--plum2);font-size:14px}}
footer{{color:var(--mut);font-size:12.5px;border-top:1px solid var(--rule);margin-top:40px;padding-top:16px}}
:focus-visible{{outline:2px solid var(--plum2);outline-offset:2px}}
@media(max-width:820px){{.grid{{grid-template-columns:1fr}}}}
</style></head><body>
<header><span class="dot" aria-hidden="true"></span><b>Metrixx</b><span>MYCAST</span></header>
<main>
<p class="when">{e(i["date"])}</p><h1>{e(i["title"])}</h1>{f'<p class="desc">{e(desc)}</p>' if desc else ''}
<video id="v" controls preload="metadata" playsinline src="{e(video_url)}"></video>
<a class="dl" href="{e(video_url)}" download>Download the MP4</a>
<div class="grid"><section class="script"><h2>Transcript</h2>{paras or '<p>No transcript.</p>'}</section>
<aside>{f'<h2>Chapters</h2><ol>{chap}</ol>' if chap else ''}</aside></div>
<footer>Made with Metrixx Topic Log. Market data as of the date above. For information only; not investment advice.</footer>
</main>
<script>{{const v=document.getElementById('v'),bs=[...document.querySelectorAll('[data-t]')];
bs.forEach(b=>b.addEventListener('click',()=>{{v.currentTime=+b.dataset.t;v.play().catch(()=>{{}})}}));
v.addEventListener('timeupdate',()=>{{let k=-1;bs.forEach((b,i)=>{{if(+b.dataset.t<=v.currentTime+.2)k=i}});bs.forEach((b,i)=>b.classList.toggle('on',i===k))}});}}</script>
</body></html>"""
