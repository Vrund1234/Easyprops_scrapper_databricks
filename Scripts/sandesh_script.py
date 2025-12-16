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

load_dotenv()  # loads .env into environment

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
# PAID PROXY (Only this IP will be exposed)
# -------------------------------------------------------------
USERNAME = os.getenv("PROXY_USERNAME")
PASSWORD = os.getenv("PROXY_PASSWORD")
HOST = os.getenv("PROXY_HOST")
PORT = os.getenv("PROXY_PORT")


PROXY_SERVER = f"http://{HOST}:{PORT}"
PROXY_AUTH = (USERNAME, PASSWORD)

PROXY_URL = f"http://{USERNAME}:{PASSWORD}@{HOST}:{PORT}"

PROXIES = {
    "http": PROXY_URL,
    "https": PROXY_URL,
}

# -------------------------------------------------------------
# Crop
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

            os.remove(image_path)
            # return cropped_path
            return os.path.abspath(cropped_path)


    except Exception as e:
        logger.error(f"Cropping error: {e}")
        return None

# -------------------------------------------------------------
# Main Capture (Fully Proxy Protected)
# -------------------------------------------------------------
def capture_screenshot(url: str, page_number: int) -> Optional[str]:

    logger.info("Testing outbound IP via paid proxy...")
    try:
        test = requests.get("https://api.ipify.org?format=json", proxies=PROXIES, timeout=20)
        logger.info(f"Proxy Outbound IP: {test.text}")
    except Exception as e:
        logger.error(f"Proxy test failed: {e}")

    logger.info("Starting screenshot capture using PAID PROXY...")

    try:
        with sync_playwright() as p:

            # 🔥 Full browser proxy (your server IP never touches the site)
            browser = p.chromium.launch(
                headless=True,
                proxy={
                    "server": PROXY_SERVER,
                    "username": USERNAME,
                    "password": PASSWORD
                },
                args=[
                    "--disable-web-security",
                    "--disable-features=IsolateOrigins,site-per-process",
                    "--ignore-certificate-errors",
                    "--disable-dev-shm-usage",
                    "--no-sandbox",
                ]
            )

            context = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36",
            )
            page = context.new_page()

            # 🔍 Attach page-level debug listeners (VERY IMPORTANT)
            page.on("console", lambda msg: logger.info(f"PAGE LOG: {msg.type}: {msg.text}"))
            # page.on("pageerror", lambda err: logger.error(f"PAGE ERROR: {err}"))
            page.on("pageerror", lambda err: logger.warning(f"PAGE JS ERROR (ignored): {err}"))
            # page.on("requestfailed", lambda req: logger.error(f"REQUEST FAILED: {req.url}"))
            page.on("requestfailed", lambda req: None)


            logger.info(f"Navigating to: {url}")

            def block_unwanted(route, request):
                blocked_keywords = [
                    "doubleclick",
                    "googlesyndication",
                    "adsystem",
                    "adservice",
                    "analytics",
                    "google-analytics",
                    "taboola",
                    "outbrain",
                    "criteo",
                    "pubmatic",
                    "openx",
                    "rubicon",
                    "inmobi",
                    "smaato",
                    "teads",
                    "yahoo",
                    "adnxs",
                    "3lift",
                    "adsrvr",
                    "bid",
                    "tracking",
                    "pixel",
                    "sync"
                ]

                if any(k in request.url.lower() for k in blocked_keywords):
                    route.abort()
                else:
                    route.continue_()

            context.route("**/*", block_unwanted)


            page.goto(url, wait_until="domcontentloaded", timeout=60000)

            # page.wait_for_selector("img.epaper-news-img", timeout=25000)
            # page.set_default_timeout(90000)
            # page.wait_for_selector("img.epaper-news-img", state="attached")

            try:
                # page.wait_for_selector("img.epaper-news-img", timeout=25000)
                page.wait_for_function(
                    "() => document.querySelectorAll('img.epaper-news-img').length > 0",
                    timeout=60000
                )
                page.set_default_timeout(90000)
                page.wait_for_selector("img.epaper-news-img", state="attached")
            except Exception as e:
                logger.error("❌ Failed to find epaper image selector")

                debug_path = "temp_screenshots/server_debug_selector.png"
                page.screenshot(path=debug_path, full_page=True)
                logger.error(f"📸 Screenshot saved at: {debug_path}")

                browser.close()
                return None

            page.evaluate("window.scrollBy(0, 1000)")
            page.wait_for_timeout(1000)

            images = page.locator("img.epaper-news-img").all()


            if len(images) < page_number:
                logger.error("Requested page number does not exist.")
                browser.close()
                return None

            images[page_number - 1].click()
            page.wait_for_timeout(2000)

            zoom = page.locator("a.new_zoom")
            if zoom.count() > 0:
                zoom.click()
                page.wait_for_timeout(2000)

            page.wait_for_selector("img.epaper-zoom-modal-page", timeout=30000)

            src = page.locator("img.epaper-zoom-modal-page").get_attribute("src")
            logger.info(f"Image URL: {src}")

            # ---------------------------------------------------------
            # DOWNLOAD IMAGE via PROXY (server IP stays hidden)
            # ---------------------------------------------------------
            temp_dir = "temp_screenshots"
            os.makedirs(temp_dir, exist_ok=True)

            filename = f"sandesh_{page_number}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
            file_path = os.path.join(temp_dir, filename)

            # img_resp = requests.get(
            #     src,
            #     headers={"User-Agent": "Mozilla/5.0"},
            #     proxies=PROXIES,
            #     timeout=40
            # )

            # with open(file_path, "wb") as f:
            #     f.write(img_resp.content)

            if not src:
                logger.error("❌ Image src is empty")
                browser.close()
                return None

            logger.info("Downloading image via browser context...")

            img_bytes = page.evaluate("""
            async (url) => {
                const res = await fetch(url, { credentials: 'include' });
                if (!res.ok) return null;
                const buf = await res.arrayBuffer();
                return Array.from(new Uint8Array(buf));
            }
            """, src)

            if not img_bytes:
                logger.error("❌ Image download failed inside browser")
                browser.close()
                return None

            with open(file_path, "wb") as f:
                f.write(bytes(img_bytes))


            browser.close()
            return crop_epaper_content(file_path)

    except Exception as e:
        logger.error(f"Scraping error: {e}")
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

    if result:
        print(f"RESULT:{result}", flush=True)
    else:
        print("ERROR:SCRAPE_FAILED", flush=True)
        sys.exit(1)

if __name__ == "__main__":
    main()
