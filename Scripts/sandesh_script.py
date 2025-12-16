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
import os

load_dotenv() 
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

logger = logging.getLogger()

# -------------------------------------------------------------
# PAID PROXY SETTINGS (PUT REAL CREDENTIALS HERE)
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
def crop_epaper_content(image_path):
    logger.info(f"Cropping image: {image_path}")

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
            output_dir = "scraped_images"
            os.makedirs(output_dir, exist_ok=True)
            cropped_path = os.path.join(output_dir, f"{base_name}_cropped{ext}")

            cropped_img.save(cropped_path)
            logger.info(f"Saved cropped image: {cropped_path}")

            os.remove(image_path)
            logger.info(f"Deleted original temp file: {image_path}")

            # return cropped_path
            # return os.path.abspath(cropped_path)
            if os.path.exists(cropped_path):
                return os.path.abspath(cropped_path)
            else:
                return None


    except Exception as e:
        logger.error(f"Cropping error: {e}")
        return None

# -------------------------------------------------------------
# Main Capture Logic (NO FREE PROXIES, ONLY PAID PROXY)
# -------------------------------------------------------------
def capture_screenshot(url: str, page_number: int) -> Optional[str]:
    logger.info("Testing outbound IP via paid proxy...")

    try:
        test = requests.get("https://api.ipify.org?format=json", proxies=PROXIES, timeout=15)
        logger.info(f"Proxy Outbound IP: {test.text}")
    except Exception as e:
        logger.error(f"Proxy test failed (proxy may not be working!): {e}")

    logger.info("Starting screenshot capture using PAID PROXY...")

    try:
        with sync_playwright() as p:

            browser = p.chromium.launch(
                headless=True,
                # proxy={
                #     "server": f"http://{HOST}:{PORT}",
                #     "username": USERNAME,
                #     "password": PASSWORD
                # }
                # ❌ DO NOT use proxy for Playwright for Sandesh
            )

            context = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                device_scale_factor=2.0
            )
            page = context.new_page()

            logger.info(f"Navigating to: {url}")

            # page.goto(url, timeout=60000)   # NOW WORKS
            page.goto(
                url,
                wait_until="domcontentloaded",
                timeout=90000
            )

            # page.goto(url, timeout=120000)
            # page.wait_for_load_state("networkidle", timeout=60000)




            page.wait_for_selector("img.epaper-news-img", timeout=25000)
            images = page.locator("img.epaper-news-img").all()
            logger.info(f"Found {len(images)} thumbnails.")

            if len(images) < page_number:
                logger.error("Requested page number does not exist.")
                browser.close()
                return None

            # images[page_number - 1].click()
            # target = images[page_number - 1]

            # target.scroll_into_view_if_needed()
            # page.wait_for_timeout(500)

            # target.click(force=True)

            index = page_number - 1

            # Scroll the thumbnail container, not the image
            page.evaluate(
                """(idx) => {
                    const imgs = document.querySelectorAll("img.epaper-news-img");
                    if (imgs[idx]) {
                        imgs[idx].scrollIntoView({behavior: "instant", block: "center"});
                    }
                }""",
                index
            )

            page.wait_for_timeout(800)

            # images.nth(index).click(force=True)
            images[index].click(force=True)


            logger.info(f"Clicked page {page_number}")

            page.wait_for_timeout(3000)

            zoom_button = page.locator("a.new_zoom")
            if zoom_button.count() > 0:
                logger.info("Clicking zoom button...")
                zoom_button.click()
                page.wait_for_timeout(2000)

            page.wait_for_selector("img.epaper-zoom-modal-page", timeout=15000)

            high_res_img = page.locator("img.epaper-zoom-modal-page")

            src = high_res_img.get_attribute("src")
            logger.info(f"High-quality image URL: {src}")

            if not src:
                logger.error("SRC attribute empty.")
                browser.close()
                return None

            temp_dir = "temp_screenshots"
            os.makedirs(temp_dir, exist_ok=True)

            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"sandesh_page_{page_number}_{timestamp}.jpg"
            file_path = os.path.join(temp_dir, filename)

            logger.info("Downloading image via paid proxy...")

            img_resp = requests.get(src, headers={"User-Agent": "Mozilla/5.0"}, proxies=PROXIES, timeout=30)

            if img_resp.status_code != 200:
                logger.error("Failed to download e-paper image.")
                browser.close()
                return None

            with open(file_path, "wb") as f:
                f.write(img_resp.content)

            logger.info(f"Saved full image: {file_path}")

            browser.close()
            return crop_epaper_content(file_path)

    except Exception as e:
        logger.error(f"Scraping error: {e}")
        return None

# -------------------------------------------------------------
# MAIN
# -------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Scrape Sandesh e-paper using PAID PROXY.")
    parser.add_argument("--url", required=True)
    parser.add_argument("--page", required=True, type=int)

    args = parser.parse_args()

    logger.info("Program started.")
    logger.info(f"URL: {args.url}, Page: {args.page}")

    result = capture_screenshot(args.url, args.page)

    if result:
        logger.info(f"Final cropped image: {result}")
        print(f"RESULT:{result}", flush=True)
    else:
        logger.error("Scraping failed.")
        sys.exit(1)   # ❗ very important


if __name__ == "__main__":
    main()