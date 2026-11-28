# netflix-host-code-bot

![version](https://img.shields.io/badge/version-v0.1.0-blue) ![status](https://img.shields.io/badge/status-first%20release-orange)

> **เวอร์ชันแรก (v0.1.0)** — ใช้งานได้จริงกับ Discord แต่ยังเป็นรุ่นเริ่มต้น ดูหัวข้อ [สถานะเวอร์ชันและข้อจำกัดที่ทราบ](#สถานะเวอร์ชันและข้อจำกัดที่ทราบ) ก่อนนำไปใช้

บอทสำหรับ **เจ้าของบัญชี Netflix** ที่ดึงรหัส/ลิงก์ยืนยัน (เช่น รหัสเข้าถึงชั่วคราว, ยืนยัน Netflix Household / Travel) จากอีเมล Netflix ใน Gmail ของตัวเอง แล้วส่งให้ **สมาชิกในครัวเรือนที่ได้รับอนุญาต** ผ่าน Discord หรือ LINE
รันในเครื่องหรือ mini server ได้ ไม่ต้องมีเซิร์ฟเวอร์กลาง

```
ลูกบ้านพิมพ์ /code (Discord) หรือ "code" (LINE)
        │
        ▼
   บอท ──► ตรวจ allowlist + cooldown ──► Gmail (IMAP, readonly) ──► หารหัส/ลิงก์ ──► ตอบกลับ
```

## ความปลอดภัย (อ่านก่อนใช้)

- **Allowlist**: ตอบเฉพาะ user ID ที่อยู่ใน `.env` (`ALLOWED_USERS`, `DISCORD_ALLOWED_USERS`, `LINE_ALLOWED_USERS`) ถ้าไม่อยู่ในรายชื่อ บอทจะตอบ **ID ของเขา** กลับไป เพื่อให้เจ้าของเอาไปเพิ่ม (รายชื่อว่าง = ไม่อนุญาตใครเลย)
- **ไม่แตะสถานะอีเมล**: เปิด INBOX แบบ readonly และใช้ `BODY.PEEK[]` เมลจะไม่ถูกมาร์คว่าอ่านแล้ว
- **เมลที่ห้ามส่งต่อเด็ดขาด** (เสี่ยงโดนยึดบัญชี): หัวข้อที่ตรงกับ `password`, `รหัสผ่าน`, `reset`, `payment`, `การชำระเงิน`, `billing`, `เปลี่ยนอีเมล` (และ `change email` ภาษาอังกฤษ) จะถูกข้ามทั้งฉบับ
- **ตรวจผู้ส่งจริง**: ค้นหา `FROM "netflix.com"` ใน IMAP เป็นแค่ substring ปลอมง่าย บอทจึงตรวจซ้ำว่าที่อยู่ผู้ส่งเป็น `netflix.com` หรือ subdomain จริงๆ
- **ลิงก์**: ส่งเฉพาะลิงก์ `https` ที่โฮสต์เป็น `netflix.com` และตรงกับ `travel/verify`, `update-primary-location`, `accountaccess`, `household`, `verify` เท่านั้น
- **ข้ามเมลเก่า**: เก่ากว่า `MAX_AGE_MIN` นาที (ค่าเริ่มต้น 15) จะไม่ถูกส่ง
- **Cooldown**: `COOLDOWN_SEC` (ค่าเริ่มต้น 20 วินาที) ต่อคน กันกดรัว
- **Discord**: ตอบแบบ ephemeral เห็นคนเดียว และปิด link preview (ลิงก์ Netflix ใช้ได้ครั้งเดียว ไม่ควรให้ใครไปเปิดก่อน)
- **LINE**: ไม่มีข้อความแบบ "เห็นคนเดียว" บอทจึงตอบรหัสเฉพาะ **แชท 1:1** เท่านั้น (ในกลุ่มจะบอกให้ไปแชทส่วนตัว)
- **Secret ทั้งหมดอยู่ใน `.env`** ซึ่งอยู่ใน `.gitignore` แล้ว ไม่มีอะไร hardcode ในโค้ด
- **Log เฉพาะ user ID** (และผลลัพธ์ เช่น sent/denied/cooldown) ไม่ log รหัส, ลิงก์ หรือหัวข้อเมล
- Webhook ของ LINE ฟังที่ `127.0.0.1` เท่านั้น และทุก request ต้องผ่านการตรวจ `X-Line-Signature`

> ใช้กับบัญชี Netflix ของคุณเองและคนในครัวเรือนที่ไว้ใจเท่านั้น ทุกคนใน allowlist จะเห็นรหัสที่ส่งถึงอีเมลของเจ้าของ

## สิ่งที่ต้องมี

- Python 3.9 ขึ้นไป (ทดสอบกับ 3.12)
- บัญชี Gmail ที่รับอีเมลจาก Netflix
- Discord และ/หรือ LINE (ตั้งค่าแยกกัน ใช้แค่อย่างใดอย่างหนึ่งก็ได้)

## ติดตั้ง

```bash
python -m venv .venv
```

เปิดใช้งาน venv

```bash
# Windows (PowerShell)
.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

คัดลอกไฟล์ตั้งค่า แล้วแก้ค่าใน `.env`

```bash
# Windows (PowerShell): Copy-Item .env.example .env
cp .env.example .env
```

## 1) ตั้งค่า Gmail (จำเป็นทั้ง Discord และ LINE)

1. เปิด 2-Step Verification ในบัญชี Google (จำเป็นสำหรับ App Password)
2. ไปที่ <https://myaccount.google.com/apppasswords> สร้าง App Password (ตั้งชื่ออะไรก็ได้ เช่น `netflix-bot`)
3. ใส่ใน `.env`

   ```
   GMAIL_USER=your.name@gmail.com
   GMAIL_APP_PASSWORD=abcdefghijklmnop
   ```

4. ตรวจว่าเปิด IMAP อยู่ (Gmail → Settings → Forwarding and POP/IMAP — ปัจจุบัน Gmail ส่วนใหญ่เปิดไว้ให้แล้ว)

> ถ้าเป็นบัญชี Google Workspace ผู้ดูแลระบบอาจปิด App Password ไว้ ต้องให้แอดมินเปิดให้

## 2) Discord

1. ไปที่ <https://discord.com/developers/applications> → **New Application**
2. แท็บ **Bot** → **Reset Token** → คัดลอกไปใส่ `DISCORD_TOKEN` (ไม่ต้องเปิด Privileged Intents)
3. แท็บ **OAuth2 → URL Generator** เลือก scope `bot` และ `applications.commands` แล้วเปิดลิงก์ที่ได้เพื่อเชิญบอทเข้าเซิร์ฟเวอร์
4. ใน Discord เปิด **Settings → Advanced → Developer Mode** จากนั้น
   - คลิกขวาที่ไอคอนเซิร์ฟเวอร์ → **Copy Server ID** → ใส่ `DISCORD_GUILD_ID` (ทำให้ `/code` ขึ้นทันที)
   - คลิกขวาที่ชื่อสมาชิก → **Copy User ID** → ใส่ `DISCORD_ALLOWED_USERS` (คั่นหลายคนด้วย `,`)
5. รันบอท

   ```bash
   python discord_bot.py
   ```

6. พิมพ์ `/code` ในเซิร์ฟเวอร์ ถ้ายังไม่อยู่ใน allowlist บอทจะตอบ ID ให้ (เห็นคนเดียว) ส่งให้เจ้าของไปเพิ่มใน `.env` แล้วรีสตาร์ทบอท

> ถ้าไม่ตั้ง `DISCORD_GUILD_ID` คำสั่งจะ sync แบบ global ซึ่ง Discord อาจใช้เวลานานกว่าจะแสดง

## 3) LINE

LINE ต้องส่ง webhook เข้ามาหาเครื่องของคุณ จึงต้องเปิด tunnel ให้ภายนอกเข้าถึงพอร์ตในเครื่องได้

### 3.1 สร้างช่อง Messaging API

1. ไปที่ <https://developers.line.biz/console/> → สร้าง Provider → สร้างช่อง **Messaging API**
2. แท็บ **Basic settings** → คัดลอก **Channel secret** ไปใส่ `LINE_CHANNEL_SECRET`
3. แท็บ **Messaging API** → ออก **Channel access token (long-lived)** แล้วใส่ `LINE_CHANNEL_ACCESS_TOKEN`
4. แท็บ **Messaging API** → เปิด **Use webhook**
5. ปิด **Auto-reply messages** (กดลิงก์ไปที่ LINE Official Account Manager) ไม่งั้นจะมีข้อความอัตโนมัติของ LINE ตอบซ้อน

### 3.2 รัน webhook

```bash
python line_bot.py
```

บอทจะฟังที่ `http://127.0.0.1:8000/callback` (เปลี่ยนพอร์ตด้วย `LINE_PORT`)

### 3.3 เปิด tunnel ด้วย cloudflared

ติดตั้ง cloudflared

```bash
# Windows
winget install --id Cloudflare.cloudflared

# macOS
brew install cloudflared
```

ลองแบบเร็ว (quick tunnel ไม่ต้องมีบัญชี แต่ URL จะเปลี่ยนทุกครั้งที่เปิดใหม่)

```bash
cloudflared tunnel --url http://127.0.0.1:8000
```

จะได้ URL แบบ `https://xxxx-xxxx.trycloudflare.com` แล้วนำไปตั้งใน LINE Developers Console → **Messaging API → Webhook URL**

```
https://xxxx-xxxx.trycloudflare.com/callback
```

กด **Verify** ต้องขึ้น Success

ถ้าจะใช้ถาวร (URL ไม่เปลี่ยน) ให้ใช้ named tunnel ที่ผูกกับโดเมนของคุณใน Cloudflare:

```bash
cloudflared tunnel login
cloudflared tunnel create netflix-bot
cloudflared tunnel route dns netflix-bot bot.example.com
cloudflared tunnel run --url http://127.0.0.1:8000 netflix-bot
```

แล้วตั้ง Webhook URL เป็น `https://bot.example.com/callback`

### 3.4 เพิ่มลูกบ้าน

1. ให้ลูกบ้านเพิ่มบอทเป็นเพื่อน (สแกน QR ในแท็บ Messaging API)
2. ลูกบ้านพิมพ์ `code` (หรือ `/code`, `รหัส`, `ขอรหัส`, `โค้ด`) ในแชท 1:1
3. ถ้ายังไม่อยู่ใน allowlist บอทจะตอบ User ID (ขึ้นต้นด้วย `U`) ให้ → เจ้าของเอาไปใส่ `LINE_ALLOWED_USERS` (คั่นด้วย `,`) แล้วรีสตาร์ท `line_bot.py`

## ทดสอบ

```bash
python -m unittest -v
```

ชุดทดสอบ `test_core.py` ครอบคลุม `parse_message` (อีเมลตัวอย่างที่มีรหัส 4 หลัก + ลิงก์ travel/verify), การกรองหัวข้อต้องห้าม, การกันลิงก์/ผู้ส่งปลอม, allowlist, cooldown และ flow ของ `fetch_latest` ด้วย IMAP จำลอง (ไม่ต่อ Gmail จริง)

## รันถาวรบน mini server

- **Windows**: ใช้ Task Scheduler สร้างงาน "At startup" รัน `.venv\Scripts\python.exe discord_bot.py` (และ `line_bot.py`, `cloudflared`) โดยตั้ง Start in เป็นโฟลเดอร์โปรเจกต์
- **Linux (systemd)** ตัวอย่าง `/etc/systemd/system/netflix-bot-discord.service`

  ```ini
  [Unit]
  Description=Netflix host code bot (Discord)
  After=network-online.target

  [Service]
  WorkingDirectory=/opt/netflix-host-code-bot
  ExecStart=/opt/netflix-host-code-bot/.venv/bin/python discord_bot.py
  Restart=on-failure
  User=netflixbot

  [Install]
  WantedBy=multi-user.target
  ```

  ใช้ `chmod 600 .env` เพื่อให้เฉพาะ user ที่รันบอทอ่านไฟล์ตั้งค่าได้

## รันด้วย Docker (แนะนำสำหรับ server)

บอท Discord ใช้แค่การเชื่อมต่อขาออก **ไม่ต้องเปิดพอร์ต** ไฟล์ที่เกี่ยวข้อง: `Dockerfile`, `docker-compose.yml`, `.dockerignore`

ค่าลับ (`.env`) **ไม่ถูกฝังใน image** compose จะอ่านจากไฟล์ `.env` ข้างๆ `docker-compose.yml` ตอนรัน และ container รันด้วย user ธรรมดา, filesystem แบบ read-only, ตัด capability ทั้งหมด

```bash
docker compose up -d --build
```

คำสั่งที่ใช้บ่อย:

```bash
docker compose logs -f
```

```bash
docker compose restart
```

```bash
docker compose down
```

- แก้ `.env` แล้วต้องรีสตาร์ท: `docker compose up -d` (compose จะสร้าง container ใหม่ให้เมื่อค่า env เปลี่ยน)
- อัปเดตโค้ด: แก้ไฟล์ แล้วรัน `docker compose up -d --build`
- `restart: unless-stopped` ทำให้บอทขึ้นเองเมื่อเปิดเครื่องหรือ Docker รีสตาร์ท (บน Linux ต้อง `sudo systemctl enable docker`)
- **อย่ารันซ้ำสองที่พร้อมกัน** (เช่น ในเครื่องตัวเองกับบน server) เพราะ token เดียวกันจะทำให้ `/code` ถูกตอบซ้ำ
- ย้ายไป server: คัดลอกโฟลเดอร์โปรเจกต์ (ไม่ต้องเอา `.venv`) แล้วส่ง `.env` ไปทาง `scp` แยกต่างหาก จากนั้นรันคำสั่งข้างบนบน server
- Docker ในไฟล์นี้ตั้งไว้สำหรับบอท Discord เท่านั้น ถ้าจะใช้ LINE ผ่าน Docker ต้องปรับให้ webhook ฟังที่ `0.0.0.0` และเปิดพอร์ตเพิ่ม

## สถานะเวอร์ชันและข้อจำกัดที่ทราบ

**v0.1.0 — เวอร์ชันแรก**

| ส่วน | สถานะ |
| --- | --- |
| Discord (`/code`) | ทดสอบใช้งานจริงแล้ว |
| Docker (Discord) | build และรัน test ผ่านแล้ว |
| LINE | เขียนและทดสอบ webhook/signature ด้วยข้อมูลจำลองเท่านั้น **ยังไม่ได้ทดสอบกับ LINE จริง** |
| `fetch_latest` กับ Gmail | ทดสอบ flow ด้วย IMAP จำลอง และทดสอบล็อกอิน Gmail จริงแล้ว |

ข้อจำกัดที่ทราบ:

- รหัส/ลิงก์ถูกดึงจากรูปแบบอีเมลของ Netflix ในปัจจุบัน ถ้า Netflix เปลี่ยนรูปแบบเมล อาจต้องปรับ `core.py`
- ใช้ Gmail ผ่าน IMAP + App Password ซึ่งให้สิทธิ์อ่านกล่องจดหมายทั้งหมด (ตัวโค้ดดึงเฉพาะเมลจาก `netflix.com`) แนะนำให้ใช้ Gmail แยกสำหรับบอทถ้าเป็นไปได้
- Cooldown และรายชื่อผู้ใช้เก็บในหน่วยความจำ/`.env` (รีสตาร์ทแล้ว cooldown เริ่มใหม่ และแก้รายชื่อต้องรีสตาร์ท)
- Docker ตั้งไว้สำหรับบอท Discord เท่านั้น
- ยังไม่ได้ระบุ License

### Changelog

- **v0.1.0** — เวอร์ชันแรก: บอท Discord (`/code`) และ LINE webhook, ดึงรหัส/ลิงก์จากเมล Netflix ใน Gmail, allowlist, cooldown, กรองเมลที่ไม่ปลอดภัย (รหัสผ่าน/การชำระเงิน/เปลี่ยนอีเมล), รองรับ Docker

## แก้ปัญหา

| อาการ | สาเหตุ/วิธีแก้ |
| --- | --- |
| `ยังไม่ได้ตั้งค่าใน .env: ...` | ยังไม่ได้ copy `.env.example` เป็น `.env` หรือกรอกค่าไม่ครบ |
| `AUTHENTICATIONFAILED` | ใช้ App Password ไม่ใช่รหัสผ่าน Gmail ปกติ และต้องเปิด 2-Step Verification |
| `/code` ไม่ขึ้นใน Discord | ตั้ง `DISCORD_GUILD_ID`, เชิญบอทด้วย scope `applications.commands`, รีสตาร์ทบอท |
| LINE Verify ไม่ผ่าน | ตรวจว่า `line_bot.py` รันอยู่, URL ลงท้าย `/callback`, `LINE_CHANNEL_SECRET` ถูกต้อง, tunnel ชี้พอร์ตตรงกับ `LINE_PORT` |
| ตอบว่า "ไม่พบอีเมลใหม่" | เมลยังมาไม่ถึง, เมลเก่ากว่า `MAX_AGE_MIN`, หัวข้อเป็นเรื่องที่ถูกบล็อก, หรือไม่มีรหัส/ลิงก์ที่ตรงเงื่อนไข |
| แก้ `.env` แล้วไม่มีผล | ต้องรีสตาร์ทบอท (โหลด `.env` ตอนเริ่มเท่านั้น) |

## โครงสร้างไฟล์

```
core.py          แกนกลาง: IMAP, parse, allowlist, cooldown, ข้อความตอบ
discord_bot.py   Discord slash command /code
line_bot.py      LINE webhook (Flask + waitress) ที่ /callback
test_core.py     unit test
requirements.txt
.env.example
Dockerfile, docker-compose.yml, .dockerignore   รันด้วย Docker
```
