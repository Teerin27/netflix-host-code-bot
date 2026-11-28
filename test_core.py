"""ทดสอบ core.py  (รัน: python -m unittest -v   หรือ   pytest)"""

import os
import unittest
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import format_datetime
from unittest import mock

import core

TRAVEL_LINK = "https://www.netflix.com/account/travel/verify?nftoken=abc123&lkid=7"

SAMPLE_HTML = """\
<html><head><style>.x{color:red}</style></head><body>
<table>
  <tr><td>Hi there,</td></tr>
  <tr><td>Enter this code to continue watching on your TV:</td></tr>
  <tr><td style="font-size:32px">4821</td></tr>
  <tr><td><a href="https://www.netflix.com/account/travel/verify?nftoken=abc123&amp;lkid=7">Get Code</a></td></tr>
  <tr><td><a href="https://www.netflix.com/browse">Browse Netflix</a></td></tr>
  <tr><td><a href="https://evil.example.com/travel/verify?next=netflix.com">fake</a></td></tr>
  <tr><td>&copy; 2026 Netflix</td></tr>
</table></body></html>
"""

SAMPLE_PLAIN = "Hi there,\n\nEnter this code to continue watching on your TV:\n\n4821\n"


def make_mail(subject="Your Netflix temporary access code",
              sender="Netflix <info@account.netflix.com>",
              age_min=2, html=SAMPLE_HTML, plain=SAMPLE_PLAIN) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = "owner@gmail.com"
    msg["Subject"] = subject
    msg["Date"] = format_datetime(datetime.now(timezone.utc) - timedelta(minutes=age_min))
    if plain is not None:
        msg.set_content(plain)
    if html is not None:
        if plain is None:
            msg.set_content(html, subtype="html")
        else:
            msg.add_alternative(html, subtype="html")
    return msg


class ParseMessageTests(unittest.TestCase):
    def test_four_digit_code_and_travel_verify_link(self):
        info = core.parse_message(make_mail())
        self.assertEqual(info["subject"], "Your Netflix temporary access code")
        self.assertEqual(info["code"], "4821")
        # เก็บเฉพาะลิงก์ netflix.com ที่เป็น travel/verify (ไม่เอา /browse และไม่เอาโดเมนปลอม)
        self.assertEqual(info["links"], [TRAVEL_LINK])

    def test_accepts_raw_bytes(self):
        info = core.parse_message(make_mail().as_bytes())
        self.assertEqual(info["code"], "4821")
        self.assertEqual(info["links"], [TRAVEL_LINK])

    def test_html_only_puts_code_on_its_own_line(self):
        info = core.parse_message(make_mail(plain=None))
        self.assertEqual(info["code"], "4821")
        self.assertEqual(info["links"], [TRAVEL_LINK])

    def test_falls_back_to_label_when_no_standalone_code(self):
        msg = make_mail(html=None, plain="รหัสของคุณคือ 123456 ใช้ได้ 15 นาที")
        self.assertEqual(core.parse_message(msg)["code"], "123456")
        msg = make_mail(html=None, plain="Your sign-in code is 9087, do not share.")
        self.assertEqual(core.parse_message(msg)["code"], "9087")

    def test_ignores_digits_that_are_not_4_to_6(self):
        msg = make_mail(html=None, plain="Call 123\n1234567\nNothing here")
        self.assertIsNone(core.parse_message(msg)["code"])

    def test_other_wanted_link_kinds(self):
        for path in ("account/update-primary-location?x=1", "accountaccess?t=1",
                     "account/household?x=1", "verify?code=1"):
            url = f"https://www.netflix.com/{path}"
            html = f'<a href="{url}">go</a>'
            info = core.parse_message(make_mail(plain=None, html=html))
            self.assertEqual(info["links"], [url], path)

    def test_rejects_spoofed_or_unsafe_links(self):
        bad = [
            "https://netflix.com.evil.com/travel/verify",
            "https://evilnetflix.com/travel/verify",
            "https://netflix.com@evil.com/travel/verify",
            "http://www.netflix.com/travel/verify",  # ไม่ใช่ https
            "https://www.netflix.com/password/verify",  # มีคำต้องห้าม
            "https://www.netflix.com/account/billing/verify",
        ]
        html = "".join(f'<a href="{u}">x</a>' for u in bad)
        self.assertEqual(core.parse_message(make_mail(plain=None, html=html))["links"], [])


class FilterTests(unittest.TestCase):
    def test_blocked_subjects(self):
        for s in ("Reset your password", "รีเซ็ตรหัสผ่านของคุณ", "Payment failed",
                  "การชำระเงินไม่สำเร็จ", "Update your billing info",
                  "เปลี่ยนอีเมลบัญชี Netflix", "Your email was changed"):
            self.assertTrue(core.is_blocked_subject(s), s)
        for s in ("Your Netflix temporary access code", "Netflix: your sign-in code",
                  "อัปเดตครัวเรือน Netflix"):
            self.assertFalse(core.is_blocked_subject(s), s)

    def test_sender_must_really_be_netflix(self):
        self.assertTrue(core.is_netflix_sender(make_mail()))
        self.assertTrue(core.is_netflix_sender(make_mail(sender="info@netflix.com")))
        for sender in ("Netflix <info@evil-netflix.com>",
                       "info@netflix.com.evil.com",
                       '"info@netflix.com" <attacker@evil.com>'):
            self.assertFalse(core.is_netflix_sender(make_mail(sender=sender)), sender)

    def test_freshness(self):
        now = datetime.now(timezone.utc)
        self.assertTrue(core.is_fresh(make_mail(age_min=5), now, 15))
        self.assertFalse(core.is_fresh(make_mail(age_min=30), now, 15))
        no_date = make_mail()
        del no_date["Date"]
        self.assertFalse(core.is_fresh(no_date, now, 15))


class HelperTests(unittest.TestCase):
    def test_ids(self):
        with mock.patch.dict(os.environ, {"X_IDS": " 1, 2 ,,Uabc ,"}):
            self.assertEqual(core.ids("X_IDS"), {"1", "2", "Uabc"})
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("X_IDS", None)
            self.assertEqual(core.ids("X_IDS"), set())

    def test_is_allowed_fails_closed(self):
        with mock.patch.dict(os.environ, {"ALLOWED_USERS": "", "D_USERS": "42"}):
            self.assertTrue(core.is_allowed(42, "ALLOWED_USERS", "D_USERS"))
            self.assertFalse(core.is_allowed(43, "ALLOWED_USERS", "D_USERS"))
            self.assertFalse(core.is_allowed("", "ALLOWED_USERS", "D_USERS"))
            self.assertFalse(core.is_allowed(1, "ALLOWED_USERS"))  # รายชื่อว่าง

    def test_cooldown(self):
        core._last_used.clear()
        with mock.patch.dict(os.environ, {"COOLDOWN_SEC": "20"}):
            self.assertEqual(core.cooldown_left("u1"), 0)
            left = core.cooldown_left("u1")
            self.assertTrue(0 < left <= 20)
            self.assertEqual(core.cooldown_left("u2"), 0)  # คนละคนไม่กระทบกัน
        with mock.patch.dict(os.environ, {"COOLDOWN_SEC": "0"}):
            self.assertEqual(core.cooldown_left("u1"), 0)

    def test_config_defaults(self):
        with mock.patch.dict(os.environ, {"MAX_AGE_MIN": "abc", "COOLDOWN_SEC": ""}):
            self.assertEqual(core.max_age_min(), 15)
            self.assertEqual(core.cooldown_sec(), 20)

    def test_format_reply(self):
        text = core.format_reply({"subject": "S", "code": "4821", "links": [TRAVEL_LINK]})
        self.assertIn("S", text)
        self.assertIn("4821", text)
        self.assertIn(TRAVEL_LINK, text)
        with mock.patch.dict(os.environ, {"MAX_AGE_MIN": "15"}):
            self.assertIn("ไม่พบอีเมลใหม่", core.format_reply(None))


class FakeIMAP:
    """IMAP จำลอง บันทึกว่าบอทเรียกอะไรบ้าง"""

    def __init__(self, messages):
        self.messages = messages  # {b"1": bytes, ...}
        self.fetches = []
        self.logged_out = False

    def login(self, user, password):
        self.credentials = (user, password)
        return "OK", [b""]

    def select(self, mailbox="INBOX", readonly=False):
        self.selected = (mailbox, readonly)
        return "OK", [b"1"]

    def search(self, charset, *criteria):
        self.criteria = criteria
        return "OK", [b" ".join(sorted(self.messages))]

    def fetch(self, num, spec):
        self.fetches.append((num, spec))
        raw = self.messages[num]
        return "OK", [(b"%s (BODY[] {%d}" % (num, len(raw)), raw), b")"]

    def logout(self):
        self.logged_out = True


class FetchLatestTests(unittest.TestCase):
    ENV = {"GMAIL_USER": "owner@gmail.com", "GMAIL_APP_PASSWORD": "abcd efgh ijkl mnop",
           "MAX_AGE_MIN": "15"}

    def run_fetch(self, messages):
        fake = FakeIMAP(messages)
        with mock.patch.dict(os.environ, self.ENV), \
                mock.patch.object(core.imaplib, "IMAP4_SSL", return_value=fake):
            return core.fetch_latest(), fake

    def test_skips_unsafe_mail_and_returns_first_good_one(self):
        messages = {
            b"1": make_mail(age_min=5).as_bytes(),                                # ดี (เก่าสุดในชุดนี้)
            b"2": make_mail(age_min=60).as_bytes(),                               # เก่าเกิน
            b"3": make_mail(sender="Netflix <x@evil-netflix.com>").as_bytes(),    # ผู้ส่งปลอม
            b"4": make_mail(subject="Reset your password").as_bytes(),            # หัวข้อต้องห้าม (ใหม่สุด)
        }
        info, fake = self.run_fetch(messages)

        self.assertEqual(info["code"], "4821")
        self.assertEqual(info["links"], [TRAVEL_LINK])
        # เปิดแบบ readonly และ fetch ด้วย BODY.PEEK[] เท่านั้น (ไม่ทำให้เมลถูกมาร์คว่าอ่านแล้ว)
        self.assertEqual(fake.selected, ("INBOX", True))
        self.assertTrue(all(spec == "(BODY.PEEK[])" for _, spec in fake.fetches))
        # ดูใหม่ก่อน
        self.assertEqual([n for n, _ in fake.fetches], [b"4", b"3", b"2", b"1"])
        # ค้น FROM "netflix.com" SINCE <วันที่>
        self.assertEqual(fake.criteria[:3], ("FROM", '"netflix.com"', "SINCE"))
        # App Password ที่มีเว้นวรรคต้องถูกเอาเว้นวรรคออก
        self.assertEqual(fake.credentials, ("owner@gmail.com", "abcdefghijklmnop"))
        self.assertTrue(fake.logged_out)

    def test_only_looks_at_10_latest(self):
        messages = {b"%d" % i: make_mail(subject="Reset your password").as_bytes()
                    for i in range(10, 25)}
        info, fake = self.run_fetch(messages)
        self.assertIsNone(info)
        self.assertEqual(len(fake.fetches), 10)

    def test_returns_none_when_nothing_usable(self):
        info, _ = self.run_fetch({b"1": make_mail(age_min=90).as_bytes()})
        self.assertIsNone(info)


if __name__ == "__main__":
    unittest.main()
