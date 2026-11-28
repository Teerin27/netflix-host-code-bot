FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# รันด้วย user ธรรมดา ไม่ใช้ root
RUN useradd --system --uid 10001 --no-create-home bot

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

# ไม่ COPY .env เข้า image: ค่าลับถูกส่งตอนรันผ่าน env_file ใน docker-compose.yml
COPY core.py discord_bot.py line_bot.py ./

USER bot

# ค่าเริ่มต้นรันบอท Discord (บอทใช้แค่การเชื่อมต่อขาออก ไม่ต้องเปิดพอร์ต)
CMD ["python", "discord_bot.py"]
