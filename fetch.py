import asyncio
import sqlite3
import hashlib
import sys
from datetime import datetime, timezone, timedelta
from pyrogram import Client, raw
from pyrogram.enums import MessageEntityType
from dotenv import load_dotenv
import os

load_dotenv()

DB_PATH = "posts.db"
MAX_PER_CHANNEL = 500


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS posts (
            id TEXT PRIMARY KEY,
            channel TEXT,
            channel_title TEXT,
            folder TEXT,
            text TEXT,
            url TEXT,
            has_media INTEGER DEFAULT 0,
            date INTEGER,
            fetched_at INTEGER,
            source_url TEXT DEFAULT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_date ON posts(date)")
    # міграції для старих таблиць
    columns = [r[1] for r in conn.execute("PRAGMA table_info(posts)").fetchall()]
    for col, definition in [
        ("folder", "TEXT DEFAULT ''"),
        ("channel_title", "TEXT DEFAULT ''"),
        ("has_media", "INTEGER DEFAULT 0"),
        ("source_url", "TEXT DEFAULT NULL"),
    ]:
        if col not in columns:
            conn.execute(f"ALTER TABLE posts ADD COLUMN {col} {definition}")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS state (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)
    conn.commit()
    return conn


def extract_source_url(msg):
    """Витягує перше зовнішнє посилання з entities повідомлення."""
    entities = msg.entities or msg.caption_entities or []
    text = msg.text or msg.caption or ""
    for entity in entities:
        url = None
        if entity.type == MessageEntityType.TEXT_LINK:
            url = entity.url
        elif entity.type == MessageEntityType.URL:
            url = text[entity.offset:entity.offset + entity.length]
        if url and not url.startswith("https://t.me") and not url.startswith("http://t.me"):
            return url
    return None


def post_hash(url, channel, text):
    key = url if url else (channel + text[:100])
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def cleanup_old(conn):
    cutoff = int((datetime.now(timezone.utc) - timedelta(days=7)).timestamp())
    conn.execute("DELETE FROM posts WHERE fetched_at < ?", (cutoff,))
    conn.commit()


async def get_folder_map(app):
    """Повертає {chat_id: folder_name} для всіх папок."""
    folder_map = {}
    try:
        result = await app.invoke(raw.functions.messages.GetDialogFilters())
        for f in result.filters:
            if not hasattr(f, "title") or not hasattr(f, "include_peers"):
                continue
            title = f.title.text if hasattr(f.title, "text") else str(f.title)
            for peer in f.include_peers:
                if hasattr(peer, "channel_id"):
                    folder_map[int("-100" + str(peer.channel_id))] = title
                elif hasattr(peer, "chat_id"):
                    folder_map[-peer.chat_id] = title
                elif hasattr(peer, "user_id"):
                    folder_map[peer.user_id] = title
    except Exception as e:
        print(f"⚠ get_folder_map: {e}")
    return folder_map


async def fetch(conn, hours=None):
    """
    hours=None — стандартний режим: читає непрочитані, маркує прочитаними
    hours=N    — разовий режим: читає всі канали за останні N годин, не маркує
    """
    new_count = 0
    now = int(datetime.now(timezone.utc).timestamp())
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours) if hours else None

    app = Client(
        "asreported_session",
        api_id=int(os.getenv("TG_API_ID")),
        api_hash=os.getenv("TG_API_HASH")
    )

    async with app:
        folder_map = await get_folder_map(app)

        async for dialog in app.get_dialogs():
            chat = dialog.chat
            unread = dialog.unread_messages_count

            if hours is None and unread == 0:
                continue

            username = chat.username.lstrip("@") if chat.username else str(chat.id)
            channel_title = chat.title or username
            folder = folder_map.get(chat.id, "")
            limit = MAX_PER_CHANNEL if hours else min(unread, MAX_PER_CHANNEL)
            saved = 0

            try:
                async for msg in app.get_chat_history(chat.id, limit=limit):
                    msg_date = msg.date if msg.date.tzinfo else msg.date.replace(tzinfo=timezone.utc)
                    if cutoff and msg_date < cutoff:
                        break
                    text = msg.text or msg.caption
                    has_media = 1 if (msg.media and not msg.text) or (msg.media and msg.caption) else 0
                    # пости без тексту але з медіа — зберігаємо якщо є caption
                    if not text:
                        if msg.media and msg.caption and len(msg.caption) >= 30:
                            text = msg.caption
                        else:
                            continue
                    if len(text) < 50:
                        continue
                    url = f"https://t.me/{username}/{msg.id}" if chat.username else None
                    source_url = extract_source_url(msg)
                    post_id = post_hash(url, username, text)
                    try:
                        conn.execute(
                            "INSERT INTO posts(id,channel,channel_title,folder,text,url,has_media,date,fetched_at,source_url) VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (post_id, username, channel_title, folder, text, url,
                             has_media, int(msg.date.timestamp()), now, source_url)
                        )
                        saved += 1
                        new_count += 1
                    except sqlite3.IntegrityError:
                        pass
                conn.commit()

                if hours is None:
                    await app.read_chat_history(chat.id)

                if saved > 0:
                    folder_label = f" [{folder}]" if folder else ""
                    label = f"{unread} непрочитаних" if hours is None else f"за {hours}г"
                    print(f"✓ {username}{folder_label} ({saved} нових / {label})")
            except Exception as e:
                print(f"✗ {username}: {e}")

    print(f"\nНових постів: {new_count}")
    total = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
    print(f"Всього в базі: {total}")


if __name__ == "__main__":
    hours = None
    if "--hours" in sys.argv:
        idx = sys.argv.index("--hours")
        hours = int(sys.argv[idx + 1])
        print(f"Режим: за останні {hours} годин (без маркування прочитаних)")
    conn = init_db()
    cleanup_old(conn)
    asyncio.run(fetch(conn, hours=hours))
    conn.close()
