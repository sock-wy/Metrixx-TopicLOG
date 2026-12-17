"""Step 2: Claude plans the scenes (types, numbers, the phrase each scene starts at)."""
from __future__ import annotations

import json
import pathlib
import re

from .util import StepError, http

PROMPT = pathlib.Path(__file__).with_name("plan_prompt.md")
TYPES = {"title", "cards", "bars", "range", "price", "compare", "probability", "yieldcurve", "list", "quote", "signoff"}
DATA_CHARTS = ("price", "compare", "probability", "yieldcurve")
# what the producer can tick for one video; "indicators" adds MA / Bollinger / RSI / MACD to price charts
CHART_CHOICES = {"price": "Price chart", "indicators": "Indicators on the price chart", "compare": "Compare several tickers",
                 "probability": "Kalshi probability", "yieldcurve": "Treasury yield curve"}


def chart_rule(charts) -> str:
    if charts is None:
        return ""
    data = [c for c in DATA_CHARTS if c in charts]
    if not data:
        return ("\n\nDATA CHARTS CHOSEN BY THE PRODUCER: none. Use no price, compare, probability or yieldcurve scenes.")
    return ("\n\nDATA CHARTS CHOSEN BY THE PRODUCER: " + ", ".join(data) + ("; indicators allowed on price charts" if "indicators" in charts else "; no indicators") +
            ". Use only these data chart types (other scene types as usual). Try to use each chosen type once where the script supports it. "
            'For every chosen type you cannot use, add to the JSON: "skipped": [{"type": "...", "why": "one short sentence"}] (e.g. the script names no Kalshi market).')


def run(script: str, keys: dict, digest: dict | None = None, note: str = "", previous: dict | None = None, charts=None) -> dict:
    if not keys.get("anthropic_api_key"):
        raise StepError("No Anthropic key: set it with Episode keys… in the app bar.")
    user = "SCRIPT\n\n" + script
    if digest:
        slim = {k: digest.get(k) for k in ("run", "top", "briefing") if k in digest}
        user += "\n\nTOPIC LOG DIGEST (JSON)\n" + json.dumps(slim, ensure_ascii=False)[:60000]
    if previous:
        user += "\n\nPREVIOUS PLAN (revise it)\n" + json.dumps(previous, ensure_ascii=False)
    if note:
        user += "\n\nCHANGES REQUESTED BY THE PRODUCER\n" + note
    user += chart_rule(charts)
    body = {"model": keys.get("claude_model") or "claude-sonnet-5-5", "max_tokens": 8000,
            "system": PROMPT.read_text(encoding="utf-8"), "messages": [{"role": "user", "content": user}]}
    r = http("POST", "https://api.anthropic.com/v1/messages",
             {"x-api-key": keys["anthropic_api_key"], "anthropic-version": "2023-06-01"}, body, timeout=300)
    text = "".join(b.get("text", "") for b in r.get("content", []) if b.get("type") == "text")
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise StepError("Claude did not return a plan.")
    try:
        plan = json.loads(m.group(0))
    except json.JSONDecodeError as e:
        raise StepError(f"The plan is not valid JSON ({e}).") from None
    return check(plan, charts)


def check(plan: dict, charts=None) -> dict:
    sc = [s for s in plan.get("scenes", []) if isinstance(s, dict) and s.get("type") in TYPES]
    if charts is not None:  # enforce the producer's choice even if Claude ignored it
        dropped = [s["type"] for s in sc if s["type"] in DATA_CHARTS and s["type"] not in charts]
        sc = [s for s in sc if not (s["type"] in DATA_CHARTS and s["type"] not in charts)]
        if "indicators" not in charts:
            for s in sc:
                s.pop("indicators", None)
        if dropped:
            plan.setdefault("notices", []).append(f"Left out {', '.join(sorted(set(dropped)))} scene(s): not chosen for this video.")
    if len(sc) < 3:
        raise StepError("The plan has fewer than three usable scenes.")
    if sc[0]["type"] != "title":
        sc.insert(0, {"type": "title", "anchor": "", "ticker": plan.get("ticker", ""), "title": plan.get("title", "")})
    plan["scenes"] = sc
    plan.setdefault("slug", "mycast_" + (plan.get("date") or "episode") + "_" + re.sub(r"[^A-Za-z0-9]", "", plan.get("ticker") or "X"))
    plan["slug"] = re.sub(r"[^A-Za-z0-9_.-]", "_", plan["slug"])
    return plan
