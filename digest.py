import sqlite3
import os
import re
import urllib.request
import json
from datetime import datetime, timezone
from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv()

DB_PATH = "posts.db"
STATE_KEY = "last_digest_at"
MIN_POSTS = 3
BLOCK_SEP = "===BLOCK==="
PROMPT_PATH = os.path.join(os.path.dirname(__file__), "digest_prompt.md")


def load_system_prompt():
    with open(PROMPT_PATH, encoding="utf-8") as f:
        return f.read()


def get_last_digest_at(conn):
    row = conn.execute("SELECT value FROM state WHERE key = ?", (STATE_KEY,)).fetchone()
    return int(row[0]) if row else 0


def set_last_digest_at(conn, ts):
    conn.execute("INSERT OR REPLACE INTO state VALUES (?, ?)", (STATE_KEY, str(ts)))
    conn.commit()


def load_posts(conn, since_ts):
    return conn.execute("""
        SELECT channel, channel_title, text, url, has_media, date, source_url
        FROM posts
        WHERE date > ? AND length(text) >= 50
        ORDER BY date ASC
    """, (since_ts,)).fetchall()


def strip_emoji(text):
    return re.sub(r'[^\w\s\u0400-\u04FF\u0020-\u007E«»—–.,!?:;()\[\]{}\'\"/\\@#$%^&*+=<>~`|-]', '', text).strip()


def build_prompt(posts, since_ts, now_ts):
    since = datetime.fromtimestamp(since_ts, tz=timezone.utc).strftime("%d.%m %H:%M")
    now = datetime.fromtimestamp(now_ts, tz=timezone.utc).strftime("%d.%m %H:%M")

    lines = [
        load_system_prompt(),
        f"---",
        f"Період: {since} — {now} UTC | Постів: {len(posts)}",
        f"---",
        "",
    ]

    for channel, title, text, url, has_media, date, source_url in posts:
        dt = datetime.fromtimestamp(date, tz=timezone.utc).strftime("%H:%M")
        display = strip_emoji(title or channel)
        channel_url = url or f"https://t.me/{channel}"
        media_note = " [медіа]" if has_media else ""
        source_part = f" | джерело: {source_url}" if source_url else ""
        lines.append(f"[{dt}] {display} | {channel_url}{source_part}{media_note}")
        lines.append(text.strip())
        lines.append("")

    return "\n".join(lines)


def generate_digest(prompt):
    client = Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
    message = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}]
    )
    return message.content[0].text


def parse_blocks(text):
    """Розбиває відповідь Claude на блоки по категоріях."""
    parts = text.split(BLOCK_SEP)
    blocks = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        lines = part.splitlines()
        category = lines[0].strip()
        body = "\n".join(lines[1:]).strip()
        if category and body:
            blocks.append((category, body))
    return blocks


def escape_html(text):
    # НЕ екранувати HTML теги посилань, тільки інші символи
    # Залишаємо <a href="...">...</a> як є
    return text


def split_message(text, limit=4000):
    if len(text) <= limit:
        return [text]
    chunks = []
    while text:
        if len(text) <= limit:
            chunks.append(text)
            break
        split_at = text.rfind("\n\n", 0, limit)
        if split_at == -1:
            split_at = text.rfind("\n", 0, limit)
        if split_at == -1:
            split_at = limit
        chunks.append(text[:split_at].rstrip())
        text = text[split_at:].lstrip()
    return chunks


def send_telegram(text, bot_token, chat_id):
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    for chunk in split_message(text):
        data = json.dumps({
            "chat_id": chat_id,
            "text": chunk,
            "parse_mode": "HTML",
            "disable_web_page_preview": True
        }).encode()
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req)
        except Exception as e:
            print(f"⚠ Telegram: {e}")


def main():
    conn = sqlite3.connect(DB_PATH)
    now_ts = int(datetime.now(timezone.utc).timestamp())
    since_ts = get_last_digest_at(conn)

    now_dt = datetime.fromtimestamp(now_ts, tz=timezone.utc)
    if since_ts:
        since_dt = datetime.fromtimestamp(since_ts, tz=timezone.utc)
        if since_dt.date() == now_dt.date():
            period = f"{since_dt.strftime('%d.%m %H:%M')} — {now_dt.strftime('%H:%M')}"
        else:
            period = f"{since_dt.strftime('%d.%m %H:%M')} — {now_dt.strftime('%d.%m %H:%M')}"
    else:
        period = f"до {now_dt.strftime('%d.%m %H:%M')}"
    print(f"Дайджест: {period}")

    posts = load_posts(conn, since_ts)
    print(f"Постів: {len(posts)}")

    if len(posts) < MIN_POSTS:
        print("Замало постів.")
        conn.close()
        return

    prompt = build_prompt(posts, since_ts, now_ts)
    print(f"Claude ({len(prompt)} символів)...")

    raw = generate_digest(prompt)

    blocks = parse_blocks(raw)
    print(f"Категорій: {len(blocks)}")

    bot_token = os.getenv("TG_BOT_TOKEN")
    chat_id = os.getenv("TG_OWNER_CHAT_ID")

    for category, body in blocks:
        message = f"<b>{escape_html(category)}</b> | {escape_html(period)}\n\n{body}"
        print(f"\n── {category} ──")
        print(body)
        if bot_token and chat_id:
            send_telegram(message, bot_token, chat_id)
            print("→ відправлено")

    set_last_digest_at(conn, now_ts)
    print(f"\nlast_digest_at: {now_ts}")
    conn.close()


if __name__ == "__main__":
    main()
