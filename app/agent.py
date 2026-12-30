"""豆奶羊毛小助手 agent core.

Runs on a Fly Sprite. Scans public RSS feeds for freebies / limited-time
offers, classifies each item as 真免费 / 要绑卡 / 有截止, writes a Chinese
daily brief, and (when configured) pushes the brief to GitHub through a
Sprites connector gateway — the GitHub token never enters the Sprite.

Optional LLM brain: if LLM_GATEWAY_URL is set (a Sprites connector gateway
base URL for OpenRouter / Gemini-compatible chat completions), the agent
asks the model to polish the brief. Without it, a deterministic rule-based
brief is produced, so the demo never depends on a paid model.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
BRIEFS = ROOT / "briefs"
CST = timezone(timedelta(hours=8))

CARD_WORDS = ["绑卡", "信用卡", "credit card", "card required", "试用", "trial", "订阅", "subscription", "自动续费", "首月"]
FREE_WORDS = ["免费", "限免", "free", "0元", "白嫖", "赠送", "优惠券", "coupon", "折扣", "discount", "羊毛", "福利", "额度", "credits"]
DEADLINE_RE = re.compile(r"(\d{1,2}月\d{1,2}日|\d{4}-\d{2}-\d{2}|截止|到期|deadline|expires|limited time|限时)", re.I)


def load_sources() -> list[dict]:
    path = ROOT / "sources.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return []


def fetch_feed(url: str, timeout: int = 15) -> list[dict]:
    # Some public feeds (e.g. linux.do RSS) 403 non-browser agents outright;
    # sources.json therefore sticks to feeds/APIs that answer plain clients.
    # Retry once: hnrss and friends intermittently time out / 502.
    last_exc: Exception | None = None
    raw = b""
    for _attempt in range(2):
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (compatible; dounai-yangmao-agent/0.2)",
            "Accept": "application/rss+xml, application/atom+xml, application/json, text/xml",
        })
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
            break
        except Exception as exc:  # noqa: BLE001 - re-raised after retry
            last_exc = exc
    else:
        raise last_exc  # type: ignore[misc]
    # JSON topic lists (V2EX /api/topics/show.json?node_name=freebie etc.)
    if raw.lstrip()[:1] in (b"[", b"{"):
        data = json.loads(raw.decode("utf-8", "replace"))
        rows = data if isinstance(data, list) else data.get("topics", [])
        return [{
            "title": (r.get("title") or "").strip(),
            "link": r.get("url") or "",
            "summary": re.sub(r"<[^>]+>", " ", r.get("content") or "").strip()[:500],
            "published": str(r.get("created") or ""),
        } for r in rows if (r.get("title") or "").strip()]
    items: list[dict] = []
    root = ET.fromstring(raw)
    # RSS 2.0
    for node in root.iter("item"):
        items.append({
            "title": (node.findtext("title") or "").strip(),
            "link": (node.findtext("link") or "").strip(),
            "summary": re.sub(r"<[^>]+>", " ", node.findtext("description") or "").strip(),
            "published": (node.findtext("pubDate") or "").strip(),
        })
    # Atom
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for node in root.findall(".//a:entry", ns):
        link = node.find("a:link", ns)
        items.append({
            "title": (node.findtext("a:title", default="", namespaces=ns) or "").strip(),
            "link": link.get("href", "") if link is not None else "",
            "summary": re.sub(r"<[^>]+>", " ", node.findtext("a:summary", default="", namespaces=ns) or "").strip(),
            "published": (node.findtext("a:updated", default="", namespaces=ns) or "").strip(),
        })
    return [i for i in items if i["title"]]


def classify(item: dict) -> dict:
    text = f"{item['title']} {item.get('summary', '')}".lower()
    for neg in ["无需绑卡", "不用绑卡", "不绑卡", "免绑卡", "no card", "no credit card"]:
        text = text.replace(neg, "")
    needs_card = any(w.lower() in text for w in CARD_WORDS)
    is_free = any(w.lower() in text for w in FREE_WORDS)
    m = DEADLINE_RE.search(f"{item['title']} {item.get('summary', '')}")
    score = (3 if is_free else 0) + (2 if m else 0) - (4 if needs_card else 0)
    if needs_card:
        bucket = "要绑卡/试用"
    elif is_free:
        bucket = "真免费"
    else:
        bucket = "待核实"
    return {**item, "bucket": bucket, "needs_card": needs_card,
            "deadline_hint": m.group(0) if m else "", "score": score,
            "id": hashlib.sha1((item["title"] + item["link"]).encode()).hexdigest()[:12]}


def llm_polish(brief_md: str) -> str | None:
    """Ask the connector-gateway LLM to add a one-line intro. Optional."""
    base = os.environ.get("LLM_GATEWAY_URL", "").rstrip("/")
    if not base:
        return None
    model = os.environ.get("LLM_MODEL", "google/gemini-flash-1.5-8b:free")
    payload = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": "你是豆奶羊毛小助手。用一句中文介绍今天的羊毛简报，提醒绑卡风险，不要编造简报里没有的优惠。"},
            {"role": "user", "content": brief_md[:4000]},
        ],
        "max_tokens": 120,
    }).encode()
    req = urllib.request.Request(f"{base}/chat/completions", data=payload,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read())
        return data["choices"][0]["message"]["content"].strip()
    except Exception:
        return None


def push_to_github(date_str: str, brief_md: str) -> dict:
    """Commit the brief via the GitHub Sprites connector gateway.

    GITHUB_GATEWAY_URL looks like
    http://sprite.internal/v1/gateway/github/<connection_id>
    No Authorization header: the gateway attaches the stored credential.
    """
    base = os.environ.get("GITHUB_GATEWAY_URL", "").rstrip("/")
    repo = os.environ.get("GITHUB_REPO", "")  # owner/name
    if not base or not repo:
        return {"pushed": False, "reason": "connector not configured"}
    path = f"briefs/{date_str}.md"
    url = f"{base}/repos/{repo}/contents/{path}"
    sha = None
    try:
        with urllib.request.urlopen(urllib.request.Request(url), timeout=20) as resp:
            sha = json.loads(resp.read()).get("sha")
    except Exception:
        sha = None
    body = {"message": f"yangmao brief {date_str}",
            "content": base64.b64encode(brief_md.encode()).decode()}
    if sha:
        body["sha"] = sha
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="PUT",
                                 headers={"Content-Type": "application/json",
                                          "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read())
        return {"pushed": True, "url": data.get("content", {}).get("html_url", "")}
    except Exception as exc:  # surfaced on the dashboard, never fatal
        return {"pushed": False, "reason": f"{type(exc).__name__}: {exc}"[:200]}


def run_scan(sources: list[dict] | None = None) -> dict:
    now = datetime.now(CST)
    date_str = now.strftime("%Y-%m-%d")
    seen: set[str] = set()
    items: list[dict] = []
    errors: list[str] = []
    for src in (sources if sources is not None else load_sources()):
        try:
            for raw in fetch_feed(src["url"]):
                # V2EX topic API returns by last reply, so old threads resurface;
                # drop epoch-stamped items older than 14 days.
                pub = str(raw.get("published") or "")
                if pub.isdigit() and now.timestamp() - int(pub) > 14 * 86400:
                    continue
                hint = src.get("hint", "")
                if hint:
                    raw = {**raw, "summary": f"{raw.get('summary', '')} {hint}"}
                item = classify({**raw, "source": src.get("name", src["url"])})
                if item["id"] in seen:
                    continue
                seen.add(item["id"])
                if item["bucket"] != "待核实" or item["deadline_hint"]:
                    items.append(item)
        except Exception as exc:
            errors.append(f"{src.get('name', src['url'])}: {type(exc).__name__}")
    items.sort(key=lambda i: -i["score"])

    lines = [f"# 豆奶羊毛简报 {date_str}", ""]
    for bucket in ["真免费", "要绑卡/试用", "待核实"]:
        group = [i for i in items if i["bucket"] == bucket]
        lines.append(f"## {bucket}（{len(group)}）")
        for i in group[:20]:
            hint = f" · ⏰{i['deadline_hint']}" if i["deadline_hint"] else ""
            lines.append(f"- [{i['title']}]({i['link']}) — {i['source']}{hint}")
        if not group:
            lines.append("- 今天没有新的。")
        lines.append("")
    brief_md = "\n".join(lines)
    intro = llm_polish(brief_md)
    if intro:
        brief_md = brief_md.replace("\n\n", f"\n\n> {intro}\n\n", 1)

    DATA.mkdir(exist_ok=True)
    BRIEFS.mkdir(exist_ok=True)
    (BRIEFS / f"{date_str}.md").write_text(brief_md, encoding="utf-8")
    result = {"date": date_str, "generated_at": now.isoformat(),
              "items": items, "errors": errors, "brief_md": brief_md,
              "llm_intro": bool(intro)}
    result["github"] = push_to_github(date_str, brief_md)
    (DATA / "latest.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


if __name__ == "__main__":
    r = run_scan()
    print(f"{r['date']} items={len(r['items'])} errors={r['errors']} github={r['github']}")
