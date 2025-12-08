# ---- Base image ----
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1

# ---- Install system dependencies (NO cleanup yet!) ----
RUN apt-get update && apt-get install -y \
    curl \
    wget \
    gnupg \
    xvfb \
    libnss3 \
    libxss1 \
    libasound2 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libxkbcommon0 \
    libgtk-3-0 \
    tesseract-ocr \
    tesseract-ocr-guj \
    gcc \
    g++ \
    libgl1 \
    libglib2.0-0 \
    --no-install-recommends

# ---- Install Google Chrome (optional but safe) ----
RUN curl -fsSL https://dl.google.com/linux/linux_signing_key.pub \
    | gpg --dearmor -o /usr/share/keyrings/googlechrome.gpg && \
    echo "deb [arch=amd64 signed-by=/usr/share/keyrings/googlechrome.gpg] http://dl.google.com/linux/chrome/deb/ stable main" \
    > /etc/apt/sources.list.d/google-chrome.list && \
    apt-get update && \
    apt-get install -y google-chrome-stable

# ---- Copy requirements ----
COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

# ---- Install Playwright + browser deps ----
# (DO NOT CLEAN apt lists BEFORE THIS STEP)
RUN pip install playwright && \
    playwright install --with-deps chromium

# ---- NOW cleanup (safe!) ----
RUN apt-get clean && rm -rf /var/lib/apt/lists/*

# ---- Copy application ----
COPY . .

EXPOSE 3501

CMD ["streamlit", "run", "app.py", "--server.port=3501", "--server.address=0.0.0.0"]
