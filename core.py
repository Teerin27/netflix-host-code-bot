"""core.py - แกนกลางของ netflix-host-code-bot (ใช้ร่วมกันทุกแพลตฟอร์ม)

หน้าที่:
  - โหลดค่าจาก .env
  - เชื่อม Gmail ผ่าน IMAP (readonly + BODY.PEEK[] ไม่ทำให้เมลถูกมาร์คว่าอ่านแล้ว)
  - คัดเมล Netflix ที่ใหม่พอและ "ปลอดภัย" แล้วดึงรหัส/ลิงก์ออกมา
  - ช่วยเรื่อง allowlist, cooldown และข้อความตอบกลับภาษาไทย

หลักความปลอดภัย: ห้าม log รหัส/ลิงก์/หัวข้อเมล (log ได้เฉพาะ user ID)
"""

from __future__ import annotations

import email
import email.policy
import imaplib
import logging
import math
import os
import re
import ssl
import threading
import time
from datetime import datetime, timedelta, timezone
from email.header import decode_header, make_header
from email.message import Message
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

# โหลด .env จากโฟลเดอร์เดียวกับไฟล์นี้ (ไม่ขึ้นกับ working directory)
load_dotenv(Path(__file__).resolve().with_name(".env"))

log = logging.getLogger("netflixbot")

IMAP_HOST = "imap.gmail.com"
FROM_FILTER = "netflix.com"
MAX_MESSAGES = 10  # ดูกี่ฉบับล่าสุด

# ---------------------------------------------------------------------------
# ค่าตั้งค่า
# ---------------------------------------------------------------------------


def _int_env(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, "").strip())
    except ValueError:
        return default
    return value if value >= 0 else default


def max_age_min() -> int:
    """อีเมลเก่ากว่ากี่นาทีให้ข้าม (MAX_AGE_MIN, ค่าเริ่มต้น 15)"""
    return _int_env("MAX_AGE_MIN", 15)


def cooldown_sec() -> int:
    """ห้ามกดซ้ำภายในกี่วินาที (COOLDOWN_SEC, ค่าเริ่มต้น 20)"""
    return _int_env("COOLDOWN_SEC", 20)


def require_env(*names: str) -> None:
    """ตรวจว่ามีค่าใน .env ครบ ถ้าไม่ครบให้ raise พร้อมบอกว่าขาดอะไร"""
    missing = [n for n in names if not os.getenv(n, "").strip()]
    if missing:
        raise RuntimeError("ยังไม่ได้ตั้งค่าใน .env: " + ", ".join(missing))


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    for noisy in ("urllib3", "discord.http", "waitress"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


# ---------------------------------------------------------------------------
# Allowlist / cooldown
# ---------------------------------------------------------------------------


def ids(env_name: str) -> set[str]:
    """แปลงรายการ ID คั่นด้วย ',' จาก env เป็น set ของ string"""
    return {p.strip() for p in os.getenv(env_name, "").split(",") if p.strip()}


def is_allowed(user_id: object, *env_names: str) -> bool:
    """user_id อยู่ในรายการของ env ใดก็ได้หรือไม่ (รายการว่าง = ไม่อนุญาตใคร)"""
    uid = str(user_id).strip()
    return bool(uid) and any(uid in ids(name) for name in env_names)


_last_used: dict[str, float] = {}
_cooldown_lock = threading.Lock()


def cooldown_left(key: str) -> int:
    """กันกดรัวต่อคน

    คืนจำนวนวินาทีที่ต้องรอ ถ้ายังไม่พ้นคูลดาวน์
    ถ้าคืน 0 แปลว่าผ่าน และเริ่มนับคูลดาวน์ใหม่ให้ key นี้ทันที
    """
    wait = cooldown_sec()
    now = time.monotonic()
    with _cooldown_lock:
        last = _last_used.get(key)
        if last is not None:
            left = wait - (now - last)
            if left > 0:
                return math.ceil(left)
        _last_used[key] = now
        return 0


# ---------------------------------------------------------------------------
# แปลง HTML -> text + เก็บ href
# ---------------------------------------------------------------------------

_BREAK_TAGS = frozenset(
    {
        "br", "p", "div", "tr", "td", "th", "li", "ul", "ol", "table",
        "h1", "h2", "h3", "h4", "h5", "h6", "section", "center",
        "blockquote", "hr",
    }
)
_SKIP_TAGS = frozenset({"script", "style"})
# ตัวอักษรล่องหน/ช่องว่างพิเศษที่อีเมลการตลาดชอบใส่
_INVISIBLE = dict.fromkeys(
    map(ord, "​‌‍⁠﻿͏­"), None
)


def _clean_lines(text: str) -> str:
    text = text.translate(_INVISIBLE).replace("\xa0", " ")
    lines = (re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines())
    return "\n".join(ln for ln in lines if ln)


class _HTMLToText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._chunks: list[str] = []
        self._skip = 0
        self.links: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP_TAGS:
            self._skip += 1
            return
        if tag in _BREAK_TAGS:
            self._chunks.append("\n")
        if tag == "a":
            for key, value in attrs:
                if key == "href" and value and value.strip():
                    self.links.append(value.strip())

    def handle_endtag(self, tag):
        if tag in _SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
            return
        if tag in _BREAK_TAGS:
            self._chunks.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self._chunks.append(data)

    def text(self) -> str:
        return _clean_lines("".join(self._chunks))


# ---------------------------------------------------------------------------
# parse_message
# ---------------------------------------------------------------------------

# ลิงก์ที่ยอมส่งต่อ (ตรวจกับ path+query ของลิงก์ netflix.com เท่านั้น)
_LINK_PATTERNS = (
    "travel/verify",
    "update-primary-location",
    "accountaccess",
    "household",
    "verify",
)
# กันเหนียว: ลิงก์ที่มีคำเหล่านี้ไม่ส่งต่อ แม้จะตรงกับ pattern ข้างบน
_LINK_BLOCK = re.compile(r"password|reset|payment|billing", re.I)

_STANDALONE_CODE = re.compile(r"^[0-9]{4,6}$", re.M)
_LABELLED_CODE = re.compile(r"(?:code|รหัส)\D{0,40}?([0-9]{4,6})(?![0-9])", re.I)

MAX_LINKS = 3


def _decode_payload(part: Message) -> str:
    payload = part.get_payload(decode=True)
    if payload is None:
        return ""
    charset = part.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset, errors="replace")
    except LookupError:
        return payload.decode("utf-8", errors="replace")


def decode_subject(msg: Message) -> str:
    raw = msg.get("Subject", "")
    try:
        return str(make_header(decode_header(str(raw)))).strip()
    except Exception:  # หัวข้อเสีย/charset แปลก ๆ
        return str(raw).strip()


def _is_wanted_link(url: str) -> bool:
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return False
    if parts.scheme.lower() != "https" or "@" in parts.netloc:
        return False
    if host != "netflix.com" and not host.endswith(".netflix.com"):
        return False
    target = f"{parts.path}?{parts.query}".lower()
    if _LINK_BLOCK.search(target):
        return False
    return any(p in target for p in _LINK_PATTERNS)


def _pick_links(hrefs: list[str]) -> list[str]:
    picked: list[str] = []
    for url in hrefs:
        if _is_wanted_link(url) and url not in picked:
            picked.append(url)
    return picked[:MAX_LINKS]


def _find_code(text: str) -> str | None:
    # 1) รหัส 4-6 หลักที่อยู่บรรทัดเดียวโดดๆ
    m = _STANDALONE_CODE.search(text)
    if m:
        return m.group(0)
    # 2) ไม่เจอ -> หาจากคำว่า code / รหัส
    m = _LABELLED_CODE.search(text)
    return m.group(1) if m else None


def parse_message(msg: Message | bytes) -> dict:
    """ดึง subject / รหัส / ลิงก์ ออกจากอีเมล

    รับได้ทั้ง email.message.Message และ bytes ดิบ
    คืน {"subject": str, "code": str | None, "links": list[str]}
    """
    if isinstance(msg, (bytes, bytearray)):
        msg = email.message_from_bytes(bytes(msg), policy=email.policy.default)

    texts: list[str] = []
    hrefs: list[str] = []
    for part in msg.walk():
        if part.is_multipart() or part.get_content_disposition() == "attachment":
            continue
        ctype = part.get_content_type()
        if ctype == "text/plain":
            texts.append(_clean_lines(_decode_payload(part)))
        elif ctype == "text/html":
            parser = _HTMLToText()
            parser.feed(_decode_payload(part))
            parser.close()
            texts.append(parser.text())
            hrefs.extend(parser.links)

    text = "\n".join(t for t in texts if t)
    return {
        "subject": decode_subject(msg),
        "code": _find_code(text),
        "links": _pick_links(hrefs),
    }


# ---------------------------------------------------------------------------
# ตัวกรองอีเมล
# ---------------------------------------------------------------------------

# เมลเหล่านี้ห้ามส่งต่อเด็ดขาด (เสี่ยงโดนยึดบัญชี)
_BLOCKED_SUBJECT = re.compile(
    r"password|รหัสผ่าน|reset|payment|การชำระเงิน|billing|เปลี่ยนอีเมล"
    r"|change.{0,20}e-?mail|e-?mail.{0,20}chang",
    re.I,
)


def is_blocked_subject(subject: str) -> bool:
    return bool(_BLOCKED_SUBJECT.search(subject or ""))


def is_netflix_sender(msg: Message) -> bool:
    """ผู้ส่งต้องเป็น netflix.com หรือ subdomain จริงๆ

    IMAP `FROM "netflix.com"` เป็นแค่การค้นหาข้อความ (substring) ปลอมได้ง่าย
    เช่น "evil-netflix.com" หรือชื่อที่แสดงมีคำว่า netflix.com จึงตรวจซ้ำที่นี่
    """
    addrs = getaddresses([str(h) for h in msg.get_all("From", [])])
    domains = [a.rsplit("@", 1)[-1].strip().lower() for _, a in addrs if "@" in a]
    return bool(domains) and all(
        d == "netflix.com" or d.endswith(".netflix.com") for d in domains
    )


def is_fresh(msg: Message, now: datetime, max_age: int) -> bool:
    """อีเมลไม่เก่ากว่า max_age นาที (header Date หายหรืออ่านไม่ได้ = ข้าม)"""
    raw = msg.get("Date")
    if not raw:
        return False
    try:
        sent = parsedate_to_datetime(str(raw))
    except (TypeError, ValueError):
        return False
    if sent.tzinfo is None:
        sent = sent.replace(tzinfo=timezone.utc)
    age = (now - sent).total_seconds()
    return -300 <= age <= max_age * 60  # เผื่อนาฬิกาเคลื่อนได้ 5 นาที


# ---------------------------------------------------------------------------
# Gmail IMAP
# ---------------------------------------------------------------------------

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _imap_date(dt: datetime) -> str:
    # ไม่ใช้ strftime("%b") เพราะขึ้นกับ locale ของเครื่อง
    return f"{dt.day:02d}-{_MONTHS[dt.month - 1]}-{dt.year}"


def fetch_latest(now: datetime | None = None) -> dict | None:
    """หาอีเมล Netflix ล่าสุดที่ใช้ได้ คืน info (ดู parse_message) หรือ None

    - INBOX แบบ readonly + BODY.PEEK[] -> ไม่ทำให้เมลถูกมาร์คว่าอ่านแล้ว
    - ค้น FROM "netflix.com" ภายใน 1 วัน ดู 10 ฉบับล่าสุด (ใหม่ก่อน)
    - ข้ามเมลที่เก่ากว่า MAX_AGE_MIN, ผู้ส่งไม่ใช่ netflix.com จริง,
      หรือ subject เป็นเรื่องรหัสผ่าน/การชำระเงิน/เปลี่ยนอีเมล
    """
    require_env("GMAIL_USER", "GMAIL_APP_PASSWORD")
    user = os.environ["GMAIL_USER"].strip()
    password = os.environ["GMAIL_APP_PASSWORD"].replace(" ", "").strip()
    now = now or datetime.now(timezone.utc)
    max_age = max_age_min()
    since = _imap_date(now - timedelta(days=1))

    # ระบุ context เอง เพื่อให้ตรวจ certificate ของ Gmail จริง
    conn = imaplib.IMAP4_SSL(
        IMAP_HOST, ssl_context=ssl.create_default_context(), timeout=30
    )
    try:
        conn.login(user, password)
        typ, _ = conn.select("INBOX", readonly=True)
        if typ != "OK":
            raise imaplib.IMAP4.error("เปิด INBOX ไม่ได้")
        typ, data = conn.search(None, "FROM", f'"{FROM_FILTER}"', "SINCE", since)
        if typ != "OK":
            raise imaplib.IMAP4.error("ค้นหาอีเมลไม่สำเร็จ")

        nums = (data[0] or b"").split()[-MAX_MESSAGES:]
        for num in reversed(nums):  # ใหม่ก่อน
            typ, parts = conn.fetch(num, "(BODY.PEEK[])")
            if typ != "OK":
                continue
            raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
            if not raw:
                continue
            msg = email.message_from_bytes(raw, policy=email.policy.default)

            if not is_netflix_sender(msg):
                continue
            if not is_fresh(msg, now, max_age):
                continue
            if is_blocked_subject(decode_subject(msg)):
                continue
            info = parse_message(msg)
            if info["code"] or info["links"]:
                return info
        return None
    finally:
        try:
            conn.logout()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# ข้อความตอบกลับ (ภาษาไทย)
# ---------------------------------------------------------------------------

ERROR_MESSAGE = "⚠️ เชื่อมต่ออีเมลไม่สำเร็จ ลองใหม่อีกครั้งในอีกสักครู่ (แจ้งเจ้าของบัญชีถ้ายังไม่หาย)"


def format_reply(info: dict | None) -> str:
    if not info:
        return (
            f"ไม่พบอีเมลใหม่ จาก Netflix ใน {max_age_min()} นาทีที่ผ่านมา\n"
            "ลองกดขอรหัส/ลิงก์ในแอป Netflix อีกครั้ง รอสักครู่ แล้วพิมพ์ขอรหัสใหม่"
        )
    lines: list[str] = []
    if info.get("subject"):
        lines.append(f"{info['subject'][:200]}")
    if info.get("code"):
        lines.append(f"รหัส: {info['code']}")
    links = info.get("links") or []
    if len(links) == 1:
        lines.append(f"ลิงก์: {links[0]}")
    else:
        for i, link in enumerate(links, 1): 
            lines.append(f"ลิงก์ {i}: {link}")
    lines.append("✅ ใช้ได้ช่วงสั้นๆ เดี่๋ยวก็มาขอใหม่ และห้ามส่งต่อให้เสี่ยหนู")
    return "\n".join(lines)


def denied_message(user_id: object) -> str:
    return (
        "⛔ คุณยังไม่ได้รับอนุญาตให้ใช้บอทนี้\n"
        f"ID ของคุณคือ: {user_id}\n"
        "ส่ง ID นี้ให้เจ้าของบัญชีเพื่อเพิ่มในรายชื่อ (.env) แล้วลองใหม่อีกครั้ง"
    )


def wait_message(seconds: int) -> str:
    return f"⏳ ใจเย็นๆ กรุณารออีก {seconds} วินาทีแล้วลองใหม่"
