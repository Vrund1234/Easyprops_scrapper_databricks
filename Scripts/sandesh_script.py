import os
import sys
import requests
import logging
from datetime import datetime
from playwright.sync_api import sync_playwright
from PIL import Image
import argparse
from typing import Optional
from dotenv import load_dotenv

# -------------------------------------------------------------
# ENV + BASE PATH (USE EXISTING MOUNTS)
# -------------------------------------------------------------
load_dotenv()

BASE_DIR = "/app"
TEMP_DIR = os.path.join(BASE_DIR, "temp_screenshots")
FINAL_DIR = os.path.join(BASE_DIR, "scraped_images")

os.makedirs(TEMP_DIR, exist_ok=True)
os.makedirs(FINAL_DIR, exist_ok=True)

# -------------------------------------------------------------
# Logging Setup
# -------------------------------------------------------------
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
    force=True
)

logger = logging.getLogger(__name__)

# -------------------------------------------------------------
# PAID PROXY SETTINGS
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
# Crop Function
# -------------------------------------------------------------
def crop_epaper_content(image_path: str) -> Optional[str]:
    try:
        with Image.open(image_path) as img:
            width, height = img.size

            crop_box = (
                int(width * 0.06),
                int(height * 0.05),
                int(width * 0.94),
                int(height * 0.95)
            )

            cropped_img = img.crop(crop_box)

            base_name, ext = os.path.splitext(os.path.basename(image_path))
            cropped_path = os.path.join(FINAL_DIR, f"{base_name}_cropped{ext}")

            cropped_img.save(cropped_path)
            logger.info(f"Saved cropped image: {cropped_path}")

        os.remove(image_path)
        return cropped_path

    except Exception as e:
        logger.error(f"Cropping failed: {e}")
        return None

# -------------------------------------------------------------
# Capture Screenshot
# -------------------------------------------------------------
def capture_screenshot(url: str, page_number: int) -> Optional[str]:
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                proxy={
                    "server": f"http://{HOST}:{PORT}",
                    "username": USERNAME,
                    "password": PASSWORD
                }
            )

            context = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                device_scale_factor=2
            )

            page = context.new_page()
            logger.info(f"Navigating to {url}")

            page.goto(url, wait_until="domcontentloaded", timeout=90000)

            page.wait_for_selector("img.epaper-news-img", timeout=30000)
            thumbs = page.locator("img.epaper-news-img").all()

            if page_number > len(thumbs):
                raise RuntimeError("Requested page number does not exist")

            thumbs[page_number - 1].click()
            page.wait_for_timeout(3000)

            zoom_btn = page.locator("a.new_zoom")
            if zoom_btn.count() > 0:
                zoom_btn.click()
                page.wait_for_timeout(2000)

            page.wait_for_selector("img.epaper-zoom-modal-page", timeout=15000)
            img_url = page.locator("img.epaper-zoom-modal-page").get_attribute("src")

            if not img_url:
                raise RuntimeError("Image URL not found")

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            temp_path = os.path.join(
                TEMP_DIR, f"sandesh_page_{page_number}_{timestamp}.jpg"
            )

            img_resp = requests.get(
                img_url,
                headers={"User-Agent": "Mozilla/5.0"},
                proxies=PROXIES,
                timeout=30
            )
            img_resp.raise_for_status()

            with open(temp_path, "wb") as f:
                f.write(img_resp.content)

            browser.close()
            return crop_epaper_content(temp_path)

    except Exception as e:
        logger.error(f"Sandesh capture failed: {e}")
        return None

# -------------------------------------------------------------
# MAIN
# -------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--page", required=True, type=int)
    args = parser.parse_args()

    result = capture_screenshot(args.url, args.page)

    if result and os.path.exists(result):
        print(f"RESULT:{result}", flush=True)
    else:
        print("RESULT:", flush=True)
        sys.exit(1)

if __name__ == "__main__":
    main()