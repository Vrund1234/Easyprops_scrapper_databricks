import requests
from bs4 import BeautifulSoup
import os
import argparse
import sys
import logging
from datetime import datetime
from typing import Optional
from dotenv import load_dotenv
import os

load_dotenv()  # loads .env into environment

# -------------------------------------------------------------
# Logging Setup
# -------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
    force=True,
)
logger = logging.getLogger()

# -------------------------------------------------------------
# PAID PROXY (ONLY FOR IMAGE DOWNLOAD)
# -------------------------------------------------------------
USERNAME = os.getenv("PROXY_USERNAME")
PASSWORD = os.getenv("PROXY_PASSWORD")
HOST = os.getenv("PROXY_HOST")
PORT = os.getenv("PROXY_PORT")


PROXY_URL = f"http://{USERNAME}:{PASSWORD}@{HOST}:{PORT}"

PROXIES = {
    "http": PROXY_URL,
    "https": PROXY_URL,
}

# -------------------------------------------------------------
# Scraper Function
# -------------------------------------------------------------
def capture_gujarat_samachar(url: str, page_num: int) -> Optional[str]:
    headers = {
        "User-Agent": "Mozilla/5.0"
    }

    # ---------------------------------------------------------
    # 1) LOAD PAGE WITHOUT PROXY (SAFE)
    # ---------------------------------------------------------
    try:
        logger.info("Requesting page with proxy (safe)...")
        # response = requests.get(url, headers=headers, timeout=20)
        response = requests.get(
            url,
            headers=headers,
            proxies=PROXIES,
            timeout=20
        )

        response.raise_for_status()
    except Exception as e:
        logger.error(f"Failed to load main page: {e}")
        return None

    # ---------------------------------------------------------
    # 2) PARSE IMAGE URL
    # ---------------------------------------------------------
    soup = BeautifulSoup(response.text, "html.parser")
    img_tags = soup.find_all("img")

    main_image_url = None

    for img in img_tags:
        src = img.get("src") or img.get("data-src")
        if not src:
            continue

        full_url = requests.compat.urljoin(url, src)

        if (
            full_url.endswith(".jpg")
            and "epaperstatic.gujaratsamachar.com/epaper/" in full_url
            and "thumbnail" not in full_url.lower()
        ):
            main_image_url = full_url
            break

    if not main_image_url:
        logger.warning("Could not find image URL.")
        return None

    logger.info(f"Image found: {main_image_url}")

    # ---------------------------------------------------------
    # 3) DOWNLOAD IMAGE VIA PROXY (THIS PART WAS FAILING BEFORE)
    # ---------------------------------------------------------
    try:
        logger.info("Downloading image via paid proxy...")

        img_resp = requests.get(
            main_image_url,
            headers=headers,
            proxies=PROXIES,
            timeout=30
        )

        if img_resp.status_code != 200:
            logger.error(f"Proxy download failed: {img_resp.status_code}")
            return None

    except Exception as e:
        logger.error(f"Proxy failed when downloading image: {e}")
        return None

    # ---------------------------------------------------------
    # 4) SAVE IMAGE
    # ---------------------------------------------------------
    os.makedirs("scraped_images", exist_ok=True)

    file_name = f"gujaratsamachar_{page_num}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
    file_path = os.path.join("scraped_images", file_name)

    with open(file_path, "wb") as f:
        f.write(img_resp.content)

    logger.info(f"Saved image: {file_path}")
    return file_path


# -------------------------------------------------------------
# CLI
# -------------------------------------------------------------
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--page", type=int, default=1)
    args = parser.parse_args()

    result = capture_gujarat_samachar(args.url, args.page)

    print(result if result else "", flush=True)
