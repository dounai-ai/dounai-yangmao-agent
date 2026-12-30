# 🥛 豆奶羊毛小助手 · Dounai Yangmao Agent

A personal agent that lives on a [Fly Sprite](https://fly.io/hackmas/) and
hunts Chinese-style 羊毛 (freebies / limited-time offers) so its human
doesn't have to.

**Built for Fly.io Hack-mas 2026** (Dec 26, 2026 – Jan 1, 2027).

## What it does

1. Wakes up on its Sprite (sleeps for free the rest of the time).
2. Scans public sources (`sources.json` — V2EX freebie/discount/free nodes via its topic API, plus Hacker News; bring your own 羊毛 sources). Retries transient failures and drops stale (>14d) posts.
3. Classifies every find into **真免费 (truly free)** vs **要绑卡/试用
   (card-required / trial trap)** vs 待核实， and flags deadline hints
   (截止 / 限时 / dates) so nothing expires unnoticed.
4. Writes a Chinese daily brief and commits it to GitHub **through a
   Sprites connector** — the GitHub token lives in the connector, never
   on the Sprite, so a prompt-injected feed item can't steal it.
5. Serves a gloriously tacky soy-milk-carton dashboard (Ugliest Sweater
   Award, we're coming for you) with today's brief and a "scan now" button.

Optional LLM brain: point `LLM_GATEWAY_URL` at a Sprites connector gateway
for OpenRouter / Gemini-compatible chat completions and the agent adds a
one-line intro to each brief. Without it, the rule-based brief still works —
no paid model required.

## Run it

```bash
cd app
python3 agent.py     # one scan -> ../briefs/YYYY-MM-DD.md + ../data/latest.json
python3 server.py    # dashboard on :8080 (PORT env to change)
```

Stdlib only. No dependencies, no build step.

## Connector wiring (on the Sprite)

```bash
# GitHub connector (OAuth in the Fly dashboard, grant this Sprite access)
export GITHUB_GATEWAY_URL="http://sprite.internal/v1/gateway/github/<connection_id>"
export GITHUB_REPO="owner/repo"

# Optional LLM connector
export LLM_GATEWAY_URL="http://sprite.internal/v1/gateway/openrouter/<connection_id>"
export LLM_MODEL="google/gemini-flash-1.5-8b:free"
```

No `Authorization` header is sent: the Sprites gateway identifies the
calling Sprite and attaches the stored credential itself.

## Why

Freebie hunting is a daily chore with traps: "free" trials that silently
convert, credits that expire, offers that need a card. This agent does the
boring scan, labels the traps, and keeps a dated paper trail in Git —
while costing ~nothing, because a sleeping Sprite bills no compute.
