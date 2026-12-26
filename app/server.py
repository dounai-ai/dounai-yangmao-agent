"""Dashboard for 豆奶羊毛小助手 — stdlib only, runs on the Sprite.

Intentionally gloriously tacky (Hack-mas Ugliest Sweater energy):
soy-milk carton colours, dashed stitching, marquee energy.
"""
from __future__ import annotations

import html
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from agent import DATA, run_scan

PORT = int(os.environ.get("PORT", "8080"))

PAGE = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>豆奶羊毛小助手 · Dounai Yangmao Agent</title>
<style>
body{{font-family:ui-rounded,system-ui,sans-serif;background:repeating-linear-gradient(45deg,#fff7e0 0 28px,#ffe9ec 28px 56px);color:#4a2c14;margin:0;padding:24px}}
.carton{{max-width:880px;margin:auto;background:#fffdf4;border:4px dashed #e2543e;border-radius:24px;padding:28px;box-shadow:0 10px 0 #f4b942}}
h1{{margin:0;font-size:34px}} .sub{{color:#8a6d3b}}
.badge{{display:inline-block;background:#2e8b57;color:#fff;border-radius:999px;padding:2px 12px;margin-right:6px;font-size:13px}}
.badge.card{{background:#e2543e}} .badge.check{{background:#f4b942;color:#4a2c14}}
li{{margin:8px 0}} a{{color:#1d6fb8}}
button{{background:#e2543e;color:#fff;border:0;border-radius:999px;padding:10px 22px;font-size:16px;cursor:pointer}}
footer{{color:#8a6d3b;font-size:13px;margin-top:24px}}
</style></head><body><div class="carton">
<h1>🥛 豆奶羊毛小助手</h1>
<p class="sub">住在 Fly Sprite 上的个人 agent：每天扫公开羊毛/限免信息，
分清<b>真免费</b>和<b>要绑卡</b>，标好截止时间，简报经 Sprites connector
存进 GitHub——密钥不进 Sprite。睡着不花钱，醒来薅羊毛。</p>
<p><button onclick="fetch('/api/run',{{method:'POST'}}).then(()=>location.reload())">▶ 现在扫一遍</button></p>
{body}
<footer>Built for Fly.io Hack-mas 2026 · runs on a Sprite · GitHub via Sprites connector ·
generated {generated}</footer>
</div></body></html>"""


def render() -> str:
    latest = DATA / "latest.json"
    if not latest.exists():
        body = "<p>还没扫过，点上面的按钮让豆奶开工。</p>"
        return PAGE.format(body=body, generated="—")
    data = json.loads(latest.read_text(encoding="utf-8"))
    parts = [f"<h2>{html.escape(data['date'])} 简报</h2>"]
    gh = data.get("github", {})
    if gh.get("pushed"):
        parts.append(f'<p>✅ 已通过 connector 存进 GitHub：<a href="{html.escape(gh.get("url", ""))}">{html.escape(gh.get("url", ""))}</a></p>')
    for bucket, cls in [("真免费", ""), ("要绑卡/试用", "card"), ("待核实", "check")]:
        group = [i for i in data["items"] if i["bucket"] == bucket]
        parts.append(f'<h3><span class="badge {cls}">{bucket}</span> {len(group)} 条</h3><ul>')
        for i in group[:20]:
            hint = f" · ⏰{html.escape(i['deadline_hint'])}" if i.get("deadline_hint") else ""
            parts.append(f'<li><a href="{html.escape(i["link"])}">{html.escape(i["title"])}</a>'
                         f' <small>{html.escape(i.get("source", ""))}{hint}</small></li>')
        if not group:
            parts.append("<li>今天没有新的。</li>")
        parts.append("</ul>")
    if data.get("errors"):
        parts.append(f"<p><small>没扫到的源：{html.escape(', '.join(data['errors']))}</small></p>")
    return PAGE.format(body="\n".join(parts), generated=html.escape(data.get("generated_at", "")))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/brief":
            latest = DATA / "latest.json"
            payload = latest.read_bytes() if latest.exists() else b'{"items":[]}'
            self._send(200, payload, "application/json; charset=utf-8")
        elif self.path == "/healthz":
            self._send(200, b"ok", "text/plain")
        else:
            self._send(200, render().encode(), "text/html; charset=utf-8")

    def do_POST(self):
        if self.path == "/api/run":
            result = run_scan()
            self._send(200, json.dumps({"date": result["date"], "items": len(result["items"]),
                                         "github": result["github"]}, ensure_ascii=False).encode(),
                       "application/json; charset=utf-8")
        else:
            self._send(404, b"not found", "text/plain")

    def _send(self, code, payload, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"dounai-yangmao-agent on :{PORT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
