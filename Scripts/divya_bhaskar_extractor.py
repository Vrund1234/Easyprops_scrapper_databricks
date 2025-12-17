import os
import time
import base64
import argparse
import sys
import logging
from datetime import datetime
from typing import Optional
import requests
import zipfile
import tempfile

from dotenv import load_dotenv

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# -------------------------------------------------------------
# Load ENV variables
# -------------------------------------------------------------
logger = logging.getLogger("bootstrap")

load_dotenv()
logger.info("Loading environment variables...")

PROXY_USERNAME = os.getenv("PROXY_USERNAME")
PROXY_PASSWORD = os.getenv("PROXY_PASSWORD")
PROXY_HOST = os.getenv("PROXY_HOST")
PROXY_PORT = os.getenv("PROXY_PORT")

missing = [k for k in ["PROXY_USERNAME", "PROXY_PASSWORD", "PROXY_HOST", "PROXY_PORT"] if not os.getenv(k)]
if missing:
    raise RuntimeError(f"Missing environment variables: {', '.join(missing)}")

# -------------------------------------------------------------
# Logging Setup
# -------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
    force=True
)

logger = logging.getLogger("scraper")

# -------------------------------------------------------------
# PROXY SETTINGS
# -------------------------------------------------------------
logger.info("Configuring proxy settings...")

PROXY_URL = f"http://{PROXY_USERNAME}:{PROXY_PASSWORD}@{PROXY_HOST}:{PROXY_PORT}"

PROXIES = {
    "http": PROXY_URL,
    "https": PROXY_URL,
}

logger.info(f"Proxy host: {PROXY_HOST}")
logger.info("Proxy authentication loaded successfully.")

def create_proxy_extension(username, password, host, port):
    manifest = """
    {
        "version": "1.0.0",
        "manifest_version": 2,
        "name": "Proxy Auth Extension",
        "permissions": [
            "proxy",
            "tabs",
            "unlimitedStorage",
            "storage",
            "<all_urls>",
            "webRequest",
            "webRequestBlocking"
        ],
        "background": {
            "scripts": ["background.js"]
        }
    }
    """

    background = f"""
    var config = {{
        mode: "fixed_servers",
        rules: {{
            singleProxy: {{
                scheme: "http",
                host: "{host}",
                port: parseInt({port})
            }},
            bypassList: ["localhost"]
        }}
    }};

    chrome.proxy.settings.set({{value: config, scope: "regular"}}, function() {{}});

    chrome.webRequest.onAuthRequired.addListener(
        function(details) {{
            return {{
                authCredentials: {{
                    username: "{username}",
                    password: "{password}"
                }}
            }};
        }},
        {{urls: ["<all_urls>"]}},
        ["blocking"]
    );
    """

    temp_dir = tempfile.mkdtemp()
    zip_path = os.path.join(temp_dir, "proxy_auth.zip")

    with zipfile.ZipFile(zip_path, "w") as zp:
        zp.writestr("manifest.json", manifest)
        zp.writestr("background.js", background)

    return zip_path


# -------------------------------------------------------------
# Selenium WebDriver (FULL PROXY)
# -------------------------------------------------------------
def create_driver(is_headless=False):
    logger.info("Initializing Chrome WebDriver...")
    logger.info(f"Headless mode: {is_headless}")

    os.environ["DISPLAY"] = ":1"

    chrome_options = Options()
    # chrome_options.add_argument(f"--proxy-server=http://{PROXY_HOST}:{PROXY_PORT}")
    # chrome_options.add_argument(
    # f"--proxy-server=http://{PROXY_USERNAME}:{PROXY_PASSWORD}@{PROXY_HOST}:{PROXY_PORT}"    
    # )
    proxy_ext = create_proxy_extension(
        PROXY_USERNAME,
        PROXY_PASSWORD,
        PROXY_HOST,
        PROXY_PORT
    )
    chrome_options.add_extension(proxy_ext)

    chrome_options.add_argument("user-data-dir=/app/DivyaBaskarChromeProfile")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("--disable-blink-features=AutomationControlled")
    chrome_options.add_argument("--disable-extensions")

    if is_headless:
        chrome_options.add_argument("--headless=new")
        chrome_options.add_argument("--disable-gpu")
        chrome_options.add_argument("--window-size=1920,1080")

    try:
        logger.info("Starting Chrome driver...")
        driver = webdriver.Chrome(options=chrome_options)

        # logger.info("Enabling Chrome DevTools Protocol...")
        # driver.execute_cdp_cmd("Network.enable", {})

        # logger.info("Injecting Proxy-Authorization header...")
        # auth_header = base64.b64encode(
        #     f"{PROXY_USERNAME}:{PROXY_PASSWORD}".encode()
        # ).decode()

        # driver.execute_cdp_cmd(
        #     "Network.setExtraHTTPHeaders",
        #     {"headers": {"Proxy-Authorization": f"Basic {auth_header}"}}
        # )

        logger.info("Chrome driver launched successfully with proxy.")
        return driver

    except Exception as e:
        logger.exception("Failed to initialize Chrome driver.")
        return None

# -------------------------------------------------------------
# Extract Blob URL and Download via Proxy
# -------------------------------------------------------------
def extract_and_download_image(driver) -> Optional[str]:
    logger.info("Starting image extraction process...")

    try:
        wait = WebDriverWait(driver, 30)

        # Cookie banner
        logger.info("Checking for cookie consent popup...")
        try:
            cookie_btn = wait.until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, "button[id*='accept']"))
            )
            cookie_btn.click()
            logger.info("Cookie popup accepted.")
            time.sleep(1.5)
        except Exception:
            logger.info("No cookie popup detected.")

        image_selector = "div.DetailPage_component_transformer__2POP4 img"
        logger.info("Waiting for image element to load...")
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, image_selector)))

        logger.info("Image element detected. Extracting image URL...")

        driver.set_script_timeout(30)
        image_url = driver.execute_async_script(
            """
            const resolve = arguments[arguments.length - 1];
            const img = document.querySelector('div.DetailPage_component_transformer__2POP4 img');
            resolve(img ? img.src : null);
            """
        )

        logger.info(f"Image URL extracted: {image_url}")

        if not image_url:
            logger.error("Image URL extraction failed.")
            return None

        # Blob handling
        if image_url.startswith("blob:"):
            logger.info("Blob image detected. Converting to Base64...")

            base64_data = driver.execute_async_script(
                """
                const resolve = arguments[arguments.length - 1];
                fetch(document.querySelector('div.DetailPage_component_transformer__2POP4 img').src)
                    .then(r => r.blob())
                    .then(b => {
                        const reader = new FileReader();
                        reader.onloadend = () => resolve(reader.result);
                        reader.readAsDataURL(b);
                    })
                    .catch(() => resolve(null));
                """
            )

            if not base64_data:
                logger.error("Blob conversion failed.")
                return None

            img_data = base64.b64decode(base64_data.split(",")[1])
            logger.info("Blob image successfully decoded.")

        else:
            logger.info("Direct image URL detected. Downloading via proxy...")

            resp = requests.get(
                image_url,
                proxies=PROXIES,
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=30
            )

            logger.info(f"Image download HTTP status: {resp.status_code}")

            if resp.status_code != 200:
                logger.error("Proxy image download failed.")
                return None

            img_data = resp.content
            logger.info("Image downloaded successfully.")

        os.makedirs("scraped_images", exist_ok=True)
        path = f"scraped_images/divyabhaskar_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"

        with open(path, "wb") as f:
            f.write(img_data)

        logger.info(f"Image saved successfully: {path}")
        return path

    except Exception as e:
        logger.exception("Unexpected error during image extraction.")
        return None

# -------------------------------------------------------------
# MAIN
# -------------------------------------------------------------
# def main_scraper(url: str, headless: bool) -> Optional[str]:
def main_scraper(url: str) -> Optional[str]:
    logger.info("Starting scraper...")
    logger.info(f"Target URL: {url}")

    # 🔑 AUTO headless logic (STREAMLIT SAFE)
    headless = True
    if "divyabhaskar.co.in" in url:
        headless = False

    logger.info(f"Final headless mode: {headless}")

    driver = create_driver(is_headless=headless)
    if not driver:
        logger.error("WebDriver creation failed.")
        return None

    try:
        logger.info("Navigating to target URL...")
        driver.get(url)

        # 🔐 Allow manual login ONLY for Divya Bhaskar
        if not headless:
            logger.info("Waiting 120s for Divya Bhaskar login via VNC...")
            time.sleep(120)

        logger.info("Page loaded. Beginning extraction...")
        return extract_and_download_image(driver)

    finally:
        if headless:
            logger.info("Closing browser (headless mode)...")
            driver.quit()
            logger.info("Browser closed.")
        else:
            logger.info("Keeping browser open for VNC debugging/login.")


# -------------------------------------------------------------
# CLI
# -------------------------------------------------------------
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    # parser.add_argument("--no-headless", action="store_true")
    args = parser.parse_args()

    # result = main_scraper(args.url, headless=not args.no_headless)
    result = main_scraper(args.url)

    print(os.path.abspath(result) if result else "", flush=True)
