# C:\Users\Devstree\Desktop\scraping-ads\Scripts\divya_bhaskar_extractor.py

import os
import time
import base64
import argparse
import sys
from datetime import datetime
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC


def create_driver(is_headless=True):
    """
    Creates a Selenium WebDriver.
    Set is_headless=False to run visibly inside a VNC session for debugging.
    """
    # This is needed to run visibly in VNC; it does no harm in headless mode.
    os.environ['DISPLAY'] = ':1'

    chrome_options = Options()
    chrome_options.add_argument("user-data-dir=/app/DivyaBaskarChromeProfile")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("--disable-blink-features=AutomationControlled")
    chrome_options.add_argument("--disable-extensions")

    if is_headless:
        chrome_options.add_argument("--headless")
        chrome_options.add_argument("--disable-gpu")
        chrome_options.add_argument("--window-size=1920,1080")
    else:
        # Options for visible VNC debugging
        chrome_options.add_argument("--window-size=1280,800")

    return webdriver.Chrome(options=chrome_options)


def extract_and_save_image(driver) -> str | None:
    """Finds the e-paper image, handles cookie banners, extracts blob data, and saves it."""
    print("Looking for the e-paper image container...", flush=True)
    try:
        wait = WebDriverWait(driver, 20)

        # Attempt to find and click a cookie consent button
        try:
            print("Checking for cookie banner...", flush=True)
            # A generic selector for "accept all" buttons.
            cookie_button_selector = "button[id*='accept']"
            cookie_button = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, cookie_button_selector)))
            cookie_button.click()
            print("Clicked cookie consent button.", flush=True)
            time.sleep(2)  # Wait for the banner to disappear
        except Exception:
            print("No cookie banner found, or it was already accepted.", flush=True)

        # Now, wait for the main image to appear
        image_selector = "div.DetailPage_component_transformer__2POP4 img"
        wait = WebDriverWait(driver, 30)
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, image_selector)))

        print("Image found. Executing script to extract blob data...", flush=True)
        driver.set_script_timeout(30)
        js_script = """
            const resolve = arguments[arguments.length - 1];
            const imgElement = document.querySelector('div.DetailPage_component_transformer__2POP4 img');
            if (!imgElement || !imgElement.src.startsWith('blob:')) return resolve(null);
            fetch(imgElement.src)
                .then(response => response.blob())
                .then(blob => {
                    const reader = new FileReader();
                    reader.onloadend = () => resolve(reader.result);
                    reader.readAsDataURL(blob);
                })
                .catch(error => resolve(null));
        """
        base64_data_url = driver.execute_async_script(js_script)

        if base64_data_url and base64_data_url.startswith('data:image/'):
            print("Blob data received, saving image...", flush=True)
            img_data = base64.b64decode(base64_data_url.split(',')[1])
            path = os.path.join("scraped_images", f"divyabhaskar_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png")
            with open(path, 'wb') as f:
                f.write(img_data)
            print(f"Image successfully saved to: {path}", flush=True)
            return path
        else:
            print("Script executed but did not return valid image data.", file=sys.stderr, flush=True)
            return None
    except Exception as e:
        print(f"Error while trying to extract image: {e}", file=sys.stderr, flush=True)
        return None


def main_scraper(url: str, headless: bool) -> str | None:
    """Main function to navigate, extract the image, or take a fallback screenshot."""
    driver = None
    try:
        output_dir = "scraped_images"
        os.makedirs(output_dir, exist_ok=True)

        driver = create_driver(is_headless=headless)
        print(f"Navigating to URL: {url}", flush=True)
        driver.get(url)

        extracted_path = extract_and_save_image(driver)

        if not extracted_path:
            print("Targeted extraction failed, taking fallback screenshot.", file=sys.stderr, flush=True)
            path = os.path.join(output_dir, f"divyabhaskar_fallback_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png")
            driver.save_screenshot(path)
            return path

        return extracted_path
    except Exception as e:
        print(f"A critical error occurred in the main scraper function: {e}", file=sys.stderr, flush=True)
        return None
    finally:
        if driver:
            driver.quit()
            print("Driver has been closed.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--no-headless", action="store_true", help="Run browser visibly for debugging")
    args = parser.parse_args()

    image_path = main_scraper(args.url, headless=False)

    if image_path:
        abs_path = os.path.abspath(image_path)
        print(abs_path, flush=True)   # Always print absolute path
