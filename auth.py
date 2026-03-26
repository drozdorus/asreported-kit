import asyncio
from pyrogram import Client
from dotenv import load_dotenv
import os

load_dotenv()

async def main():
    app = Client(
        "asreported_session",
        api_id=int(os.getenv("TG_API_ID")),
        api_hash=os.getenv("TG_API_HASH"),
        phone_number=os.getenv("TG_PHONE")
    )
    async with app:
        me = await app.get_me()
        print(f"Logged in as: {me.first_name} (@{me.username})")

asyncio.run(main())
