"""discord_bot.py - บอท Discord (discord.py 2.x) คำสั่ง /code

- ตอบแบบ ephemeral (เห็นคนเดียว)
- ตั้ง DISCORD_GUILD_ID เพื่อ sync คำสั่งเข้าเซิร์ฟเวอร์ทันที
  (ถ้าไม่ตั้ง จะ sync แบบ global ซึ่ง Discord อาจใช้เวลานานกว่าจะขึ้น)
- อนุญาตเฉพาะ user ID ใน ALLOWED_USERS / DISCORD_ALLOWED_USERS
- log เฉพาะ user ID ห้าม log รหัสหรือลิงก์
"""

from __future__ import annotations

import asyncio
import logging
import os

import discord
from discord import app_commands

import core

log = logging.getLogger("netflixbot.discord")

ALLOW_ENVS = ("ALLOWED_USERS", "DISCORD_ALLOWED_USERS")


class CodeBot(discord.Client):
    def __init__(self) -> None:
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self) -> None:
        guild_id = os.getenv("DISCORD_GUILD_ID", "").strip()
        if guild_id:
            guild = discord.Object(id=int(guild_id))
            self.tree.copy_global_to(guild=guild)
            try:
                await self.tree.sync(guild=guild)
            except discord.Forbidden:
                raise SystemExit(
                    "sync คำสั่งไม่ได้ (Missing Access): บอทยังไม่ได้อยู่ในเซิร์ฟเวอร์ที่ตั้งใน "
                    "DISCORD_GUILD_ID หรือถูกเชิญโดยไม่มี scope applications.commands\n"
                    "-> เชิญบอทใหม่ด้วยลิงก์ที่ติ๊กทั้ง bot และ applications.commands "
                    "และตรวจว่า DISCORD_GUILD_ID เป็น Server ID (ไม่ใช่ Channel/User ID)"
                ) from None
            log.info("sync คำสั่งเข้าเซิร์ฟเวอร์ %s แล้ว", guild_id)
        else:
            await self.tree.sync()
            log.info("sync คำสั่งแบบ global แล้ว (อาจใช้เวลาสักพักกว่าจะขึ้น)")

    async def on_ready(self) -> None:
        log.info("พร้อมใช้งานในชื่อ %s", self.user)


client = CodeBot()


@client.tree.command(name="code", description="ขอรหัส/ลิงก์ยืนยัน Netflix ล่าสุด (เห็นคนเดียว)")
async def code_command(interaction: discord.Interaction) -> None:
    uid = str(interaction.user.id)

    if not core.is_allowed(uid, *ALLOW_ENVS):
        log.info("denied user=%s", uid)
        await interaction.response.send_message(core.denied_message(uid), ephemeral=True)
        return

    left = core.cooldown_left(f"discord:{uid}")
    if left:
        log.info("cooldown user=%s", uid)
        await interaction.response.send_message(core.wait_message(left), ephemeral=True)
        return

    # IMAP ใช้เวลาเกิน 3 วินาทีได้ ต้อง defer ก่อนไม่งั้น interaction หมดอายุ
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        info = await asyncio.to_thread(core.fetch_latest)
    except Exception:
        log.exception("fetch_latest ล้มเหลว user=%s", uid)
        await interaction.followup.send(core.ERROR_MESSAGE, ephemeral=True)
        return

    log.info("sent user=%s found=%s", uid, info is not None)
    # suppress_embeds: กันไม่ให้ Discord ไปเปิดลิงก์เพื่อทำ preview (ลิงก์ Netflix ใช้ครั้งเดียว)
    await interaction.followup.send(
        core.format_reply(info), ephemeral=True, suppress_embeds=True
    )


def main() -> None:
    core.setup_logging()
    core.require_env("GMAIL_USER", "GMAIL_APP_PASSWORD", "DISCORD_TOKEN")
    guild_id = os.getenv("DISCORD_GUILD_ID", "").strip()
    if guild_id and not guild_id.isdigit():
        raise SystemExit("DISCORD_GUILD_ID ต้องเป็นตัวเลข")
    if not (core.ids("ALLOWED_USERS") | core.ids("DISCORD_ALLOWED_USERS")):
        log.warning("ยังไม่มี user ในรายชื่ออนุญาต: ใครก็ตามที่พิมพ์ /code จะได้ ID กลับไปให้เอามาใส่ใน .env")
    # log_handler=None: ใช้ logging ที่ตั้งไว้ใน core.setup_logging() แทน
    client.run(os.environ["DISCORD_TOKEN"].strip(), log_handler=None)


if __name__ == "__main__":
    main()
