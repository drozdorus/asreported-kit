import json
import os
import sqlite3
import subprocess
import urllib.request
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("TG_BOT_TOKEN")
OWNER_ID = int(os.getenv("TG_OWNER_CHAT_ID"))
DB_PATH = os.path.join(os.path.dirname(__file__), "posts.db")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PYTHON = os.path.join(BASE_DIR, "venv", "bin", "python")


def tg(method, **params):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    data = json.dumps(params).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        resp = urllib.request.urlopen(req, timeout=35)
        return json.loads(resp.read())
    except Exception as e:
        print(f"⚠ tg/{method}: {e}")
        return {}


def send(chat_id, text):
    tg("sendMessage", chat_id=chat_id, text=text, parse_mode="HTML")


def run_script(script):
    return subprocess.run(
        [PYTHON, script],
        capture_output=True, text=True, cwd=BASE_DIR
    )


def cmd_status(chat_id):
    try:
        conn = sqlite3.connect(DB_PATH)
        total = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
        row = conn.execute("SELECT value FROM state WHERE key = 'last_digest_at'").fetchone()
        last_ts = int(row[0]) if row else None
        since_last = conn.execute(
            "SELECT COUNT(*) FROM posts WHERE date > ?", (last_ts or 0,)
        ).fetchone()[0]
        conn.close()

        if last_ts:
            last_str = datetime.fromtimestamp(last_ts, tz=timezone.utc).strftime("%d.%m %H:%M UTC")
        else:
            last_str = "ніколи"

        send(chat_id, (
            f"📊 <b>Статус</b>\n\n"
            f"Постів в базі: {total}\n"
            f"Нових з останнього дайджесту: {since_last}\n"
            f"Останній дайджест: {last_str}"
        ))
    except Exception as e:
        send(chat_id, f"⚠ Помилка: {e}")


def summary_lines(stdout, prefix_lines=4):
    """Повертає перші рядки виводу (метадані), без тіла новин."""
    lines = [l for l in stdout.strip().splitlines() if l.strip()]
    return "\n".join(lines[:prefix_lines])


def cmd_fetch(chat_id):
    send(chat_id, "⏳ Фетч...")
    r = run_script("fetch.py")
    out = summary_lines(r.stdout + r.stderr, prefix_lines=6)
    send(chat_id, f"✅ Фетч завершено\n<pre>{out}</pre>" if out else "✅ Готово")


def cmd_digest(chat_id):
    send(chat_id, "⏳ Фетч + дайджест...")
    r1 = run_script("fetch.py")
    r2 = run_script("digest.py")
    out = summary_lines(r2.stdout + r2.stderr, prefix_lines=4)
    send(chat_id, f"✅ Дайджест відправлено\n<pre>{out}</pre>" if out else "✅ Готово")


COMMANDS = {
    "/status": cmd_status,
    "/fetch": cmd_fetch,
    "/digest": cmd_digest,
}


def handle(msg):
    chat_id = msg.get("chat", {}).get("id")
    if chat_id != OWNER_ID:
        return
    text = (msg.get("text") or "").strip().split("@")[0]
    handler = COMMANDS.get(text)
    if handler:
        handler(chat_id)
    elif text.startswith("/"):
        send(chat_id, "Команди: /status, /fetch, /digest")


def main():
    print("bot.py started")
    offset = 0
    while True:
        result = tg("getUpdates", offset=offset, timeout=30)
        for update in result.get("result", []):
            offset = update["update_id"] + 1
            if "message" in update:
                handle(update["message"])


if __name__ == "__main__":
    main()
