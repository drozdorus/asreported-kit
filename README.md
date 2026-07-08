# AsReported

AI-powered Telegram news aggregator. Reads channels you follow, filters out noise and manipulative language, and delivers a clean fact-based digest 5 times a day.

Self-hosted, single-user by design — you run it on your own VPS against your own Telegram account and Anthropic API key, and own the data. This is the public, self-hoster-ready kit extracted from a private instance that has been running in daily production use since March 2026.

## How it works

```
cron (07:00, 10:00, 15:00, 20:00, 22:30, your timezone)
  → fetch.py  — reads unread posts from all subscribed channels via Pyrofork → posts.db
  → digest.py — posts since last digest → Claude API → categorized digest → Telegram bot
```

Channels are organized via **Telegram folders** on the reader account. Folder name = topic (e.g. `ai`, `crypto`, `ua`, `biz`). Add or remove channels by subscribing and moving them in Telegram — no code changes needed.

## Requirements

- Python 3.10+
- A separate Telegram account for reading (not your main)
- Anthropic API key
- A Telegram bot ([@BotFather](https://t.me/BotFather))

## Setup

**1. Clone and install dependencies**

```bash
git clone https://github.com/drozdorus/asreported-kit.git
cd asreported-kit
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

**2. Configure environment**

```bash
cp .env.example .env
```

Fill in `.env`:
- `TG_API_ID` / `TG_API_HASH` — from [my.telegram.org](https://my.telegram.org)
- `TG_PHONE` — phone number of the reader account
- `ANTHROPIC_API_KEY` — from [console.anthropic.com](https://console.anthropic.com)
- `TG_BOT_TOKEN` — from [@BotFather](https://t.me/BotFather)
- `TG_OWNER_CHAT_ID` — your Telegram user ID (e.g. from [@userinfobot](https://t.me/userinfobot))

**3. Authorize the reader account**

```bash
python auth.py
```

This creates `asreported_session.session` — keep it safe, never commit it.

**4. Organize your channels**

In Telegram, create folders on the reader account and subscribe to channels. Folder name becomes the topic label in the digest. Example folders: `ai`, `crypto`, `tech`, `biz`, `fun`.

**5. Set up the digest prompt**

```bash
cp digest_prompt.example.md digest_prompt.md
```

Edit `digest_prompt.md` to set your categories and filtering rules.

**6. Run manually to test**

```bash
python fetch.py
python digest.py
```

**7. Set up cron**

```bash
crontab -e
```

```
TZ=UTC
0 7  * * * cd /path/to/asreported-kit && venv/bin/python fetch.py >> /var/log/asreported.log 2>&1 && venv/bin/python digest.py >> /var/log/asreported.log 2>&1
0 10 * * * cd /path/to/asreported-kit && venv/bin/python fetch.py >> /var/log/asreported.log 2>&1 && venv/bin/python digest.py >> /var/log/asreported.log 2>&1
0 15 * * * cd /path/to/asreported-kit && venv/bin/python fetch.py >> /var/log/asreported.log 2>&1 && venv/bin/python digest.py >> /var/log/asreported.log 2>&1
0 20 * * * cd /path/to/asreported-kit && venv/bin/python fetch.py >> /var/log/asreported.log 2>&1 && venv/bin/python digest.py >> /var/log/asreported.log 2>&1
30 22 * * * cd /path/to/asreported-kit && venv/bin/python fetch.py >> /var/log/asreported.log 2>&1 && venv/bin/python digest.py >> /var/log/asreported.log 2>&1
```

## Customizing the digest

Edit `digest_prompt.md` to fit your topic focus — categories, priorities, filtering rules, language tone. The file is read on every run, no restart needed.

When a post contains a link to an external source, the digest shows two links: the Telegram post and the original source.

`digest_prompt.example.md` ships with sensible defaults:
- Manipulative language ("shocking", "catastrophe", hyperboles) → replaced with facts
- Human interest stories without geopolitical impact → filtered out
- Ads, minor local news, second-tier officials → filtered out
- Aggressive aggregation: multiple posts on the same event → one item

## Remote management via OpenClaw

The bot supports [OpenClaw](https://openclaw.ai) — an AI agent that runs on the server and connects to the same Telegram bot. It lets you adjust the digest through natural language, without touching files manually.

Examples:
- "filter out more crypto news"
- "add a separate block for AI"
- "make summaries shorter"

OpenClaw edits `digest_prompt.md` directly and pushes the change to git. The next digest run picks it up automatically.

**Install on the server:**

```bash
npm i -g openclaw
openclaw onboard
```

Connect it to the same `@YourBot` and it will respond to messages alongside the `/status`, `/fetch`, `/digest` commands.

## fetch.py options

```bash
python fetch.py                # reads unread messages, marks as read
python fetch.py --hours 6      # reads all posts from last 6 hours, no marking
```

## Database

SQLite `posts.db`, auto-created on first run. Posts older than 7 days are cleaned up automatically.

| Column          | Description                     |
| --------------- | ------------------------------- |
| `channel`       | Channel username                |
| `channel_title` | Display name (emoji stripped)   |
| `folder`        | Telegram folder name            |
| `text`          | Post text                       |
| `url`           | Direct link to message          |
| `source_url`    | External URL from post (if any) |
| `has_media`     | 1 if post has photo/video       |
| `date`          | Post timestamp                  |

## Cost estimate

| Component                     | Cost     |
| ----------------------------- | -------- |
| VPS (e.g. Hetzner CX23)       | ~€3/mo   |
| Claude API (~100k tokens/day) | ~$3–8/mo |
| Pyrofork                      | free     |
