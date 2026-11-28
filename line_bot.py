"""line_bot.py - LINE Messaging API webhook (Flask) ที่ /callback

- ตรวจ X-Line-Signature (HMAC-SHA256 + base64 ด้วย LINE_CHANNEL_SECRET) ก่อนทำอะไรทั้งนั้น
- ทริกเกอร์เมื่อพิมพ์: code, /code, รหัส, ขอรหัส, โค้ด
- ตอบด้วย reply API ของ LINE ผ่าน requests
- อนุญาตเฉพาะ user ID ใน ALLOWED_USERS / LINE_ALLOWED_USERS
- LINE ไม่มีข้อความ "เห็นคนเดียว" จึงตอบเฉพาะแชท 1:1 เท่านั้น (ไม่ตอบรหัสในกลุ่ม)
- log เฉพาะ user ID ห้าม log รหัสหรือลิงก์
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import threading

import requests
from flask import Flask, abort, request

import core

log = logging.getLogger("netflixbot.line")

LINE_REPLY_URL = "https://api.line.me/v2/bot/message/reply"
ALLOW_ENVS = ("ALLOWED_USERS", "LINE_ALLOWED_USERS")
TRIGGERS = frozenset({"code", "/code", "รหัส", "ขอรหัส", "โค้ด"})

app = Flask(__name__)


def verify_signature(body: bytes, signature: str, secret: str) -> bool:
    """ตรวจ X-Line-Signature = base64(HMAC-SHA256(channel_secret, body))"""
    if not secret:  # secret ว่าง = ใครก็ปลอม signature ได้ จึงห้ามผ่านเด็ดขาด
        return False
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).digest()
    expected = base64.b64encode(digest)
    return hmac.compare_digest(expected, (signature or "").encode("utf-8"))


def reply(reply_token: str, text: str) -> None:
    token = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
    resp = requests.post(
        LINE_REPLY_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={
            "replyToken": reply_token,
            "messages": [{"type": "text", "text": text[:5000]}],
        },
        timeout=10,
    )
    if resp.status_code != 200:
        # ไม่ log body ของ response/request เพื่อไม่ให้รหัสหลุดลง log
        log.warning("LINE reply ล้มเหลว status=%s", resp.status_code)


def handle_event(event: dict) -> None:
    try:
        if event.get("type") != "message":
            return
        message = event.get("message") or {}
        if message.get("type") != "text":
            return
        if str(message.get("text", "")).strip().lower() not in TRIGGERS:
            return  # คุยเรื่องอื่น ไม่ตอบ

        reply_token = event.get("replyToken")
        if not reply_token:
            return
        source = event.get("source") or {}
        uid = source.get("userId")

        if source.get("type") != "user" or not uid:
            reply(reply_token, "🔒 เพื่อความปลอดภัย กรุณาแชทส่วนตัว (1:1) กับบอทเพื่อขอรหัส")
            return

        if not core.is_allowed(uid, *ALLOW_ENVS):
            log.info("denied user=%s", uid)
            reply(reply_token, core.denied_message(uid))
            return

        left = core.cooldown_left(f"line:{uid}")
        if left:
            log.info("cooldown user=%s", uid)
            reply(reply_token, core.wait_message(left))
            return

        try:
            info = core.fetch_latest()
        except Exception:
            log.exception("fetch_latest ล้มเหลว user=%s", uid)
            reply(reply_token, core.ERROR_MESSAGE)
            return

        log.info("sent user=%s found=%s", uid, info is not None)
        reply(reply_token, core.format_reply(info))
    except Exception:
        log.exception("handle_event ล้มเหลว")


@app.post("/callback")
def callback():
    secret = os.getenv("LINE_CHANNEL_SECRET", "").strip()
    if not secret:
        log.error("ยังไม่ได้ตั้ง LINE_CHANNEL_SECRET")
        abort(500)

    body = request.get_data()
    if not verify_signature(body, request.headers.get("X-Line-Signature", ""), secret):
        log.warning("signature ไม่ถูกต้อง")
        abort(400)

    payload = request.get_json(silent=True, force=True)
    events = payload.get("events", []) if isinstance(payload, dict) else []
    for event in events:
        if isinstance(event, dict):
            # ตอบ 200 ให้ LINE ทันที แล้วค่อยไปเปิด Gmail ใน thread (กัน webhook timeout)
            threading.Thread(target=handle_event, args=(event,), daemon=True).start()
    return "OK", 200


def main() -> None:
    core.setup_logging()
    core.require_env(
        "GMAIL_USER", "GMAIL_APP_PASSWORD",
        "LINE_CHANNEL_SECRET", "LINE_CHANNEL_ACCESS_TOKEN",
    )
    if not (core.ids("ALLOWED_USERS") | core.ids("LINE_ALLOWED_USERS")):
        log.warning("ยังไม่มี user ในรายชื่ออนุญาต: ใครก็ตามที่พิมพ์ code จะได้ ID กลับไปให้เอามาใส่ใน .env")

    port = int(os.getenv("LINE_PORT", "8000"))
    from waitress import serve

    log.info("LINE webhook ฟังที่ http://127.0.0.1:%s/callback", port)
    # bind เฉพาะ localhost: ให้ tunnel (cloudflared) เป็นทางเข้าทางเดียว
    serve(app, host="127.0.0.1", port=port)


if __name__ == "__main__":
    main()
