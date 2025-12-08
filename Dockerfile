# Dockerfile

# Use an official Python runtime as a parent image
FROM python:3.12-slim

# Set the working directory in the container
WORKDIR /app
ENV PYTHONUNBUFFERED=1

# Install all system dependencies in a single, efficient layer
RUN apt-get update && apt-get install -y \
    # --- Tools for adding software repositories ---
    curl \
    gnupg \
    wget \
    # --- VNC and Desktop Environment for setup ---
    xvfb \
    tightvncserver \
    xfce4 \
    xfce4-goodies \
    dbus-x11 \
    # --- THE FIX: Install the core fonts needed by the X server ---
    xfonts-base \
    # --- CRITICAL: Add missing font and other dependencies for Chrome ---
    fonts-liberation \
    libnss3 \
    # --- Your other system dependencies ---
    unixodbc-dev \
    tesseract-ocr \
    tesseract-ocr-guj \
    gcc \
    g++ \
    libgl1 \
    libglib2.0-0 \
    --no-install-recommends && \
    \
    # --- Add Google Chrome's official repository (more reliable than wget) ---
    curl -fsSL https://dl.google.com/linux/linux_signing_key.pub | gpg --dearmor -o /usr/share/keyrings/google-chrome-keyring.gpg && \
    echo "deb [arch=amd64 signed-by=/usr/share/keyrings/google-chrome-keyring.gpg] http://dl.google.com/linux/chrome/deb/ stable main" > /etc/apt/sources.list.d/google-chrome.list && \
    \
    # --- Add Microsoft's official repository for ODBC ---
    curl -fsSL https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor -o /usr/share/keyrings/microsoft-prod.gpg && \
    curl -fsSL https://packages.microsoft.com/config/debian/12/prod.list > /etc/apt/sources.list.d/mssql-release.list && \
    \
    # --- Update package lists again after adding new repositories ---
    apt-get update && \
    \
    # --- Now install software from the new repositories ---
    ACCEPT_EULA=Y apt-get install -y \
    google-chrome-stable \
    msodbcsql18 \
    --no-install-recommends && \
    \
    # # --- Clean up to reduce final image size ---
    # apt-get clean && \
    # rm -rf /var/lib/apt/lists/*


# Copy the requirements file into the container
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt


# --- Install Playwright and browsers ---
RUN pip install playwright && \
    python -m playwright install --with-deps


# Cleanup
RUN apt-get clean && \
    rm -rf /var/lib/apt/lists/*

# Copy the rest of your application's code into the container
COPY . .

# Expose the port Streamlit runs on
EXPOSE 3501
EXPOSE 3901

# Command to run the Streamlit app when the container launches
CMD ["streamlit", "run", "app.py", "--server.port=3501", "--server.address=0.0.0.0", "--server.headless=true"]