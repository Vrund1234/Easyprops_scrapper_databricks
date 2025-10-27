from playwright.sync_api import sync_playwright, Error
from PIL import Image
import os
from datetime import datetime
import argparse
import sys
from typing import Optional
import requests
import re
import time


def crop_epaper_content(image_path):
    """Crop borders from the e-paper image."""
    try:
        with Image.open(image_path) as img:
            width, height = img.size
            top_crop = int(height * 0.05)
            bottom_crop = int(height * 0.95)
            left_crop = int(width * 0.06)
            right_crop = int(width * 0.94)
            crop_box = (left_crop, top_crop, right_crop, bottom_crop)
            cropped_img = img.crop(crop_box)
            
            output_dir = "scraped_images"
            os.makedirs(output_dir, exist_ok=True)
            base_name, extension = os.path.splitext(image_path)
            cropped_path = os.path.join(output_dir, f"{os.path.basename(base_name)}_cropped{extension}")
            
            cropped_img.save(cropped_path)
            if os.path.exists(image_path):
                os.remove(image_path)
            return cropped_path
    except Exception as e:
        print(f"Error in crop_epaper_content: {e}", file=sys.stderr)
        return None


def modify_image_url(src: str) -> str:
    """Ensure the image URL ends with ?w=10000 for high resolution."""
    if not src:
        return src
    
    if re.search(r"\?w=\d+", src):
        src = re.sub(r"\?w=\d+", "?w=10000", src)
    elif "?" in src:
        src = f"{src}&w=10000"
    else:
        src = f"{src}?w=10000"
    
    return src


def capture_screenshot(url: str, page_number: int, delay: int = 5) -> Optional[str]:
    """Capture image directly from main page (no zoom)."""
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                device_scale_factor=2.0
            )
            page = context.new_page()
            page.goto(url, timeout=60000)

            # Wait for main carousel images to load
            page.wait_for_selector("img.d-block.w-100", timeout=40000)

            # 🔥 Extra delay to ensure full-quality image loads
            print(f"Waiting {delay} seconds for high-quality image to load...")
            time.sleep(delay)

            images = page.locator("img.d-block.w-100").all()
            if len(images) < page_number:
                print(f"Requested page {page_number} not found. Total pages: {len(images)}", file=sys.stderr)
                return None

            # Extract and enhance the image src
            src = images[page_number - 1].get_attribute("src")
            if not src:
                print("No image source found.", file=sys.stderr)
                return None

            # 🧠 Modify the width parameter to w=10000
            src = modify_image_url(src)

            # ✅ Download the image
            temp_dir = "temp_screenshots"
            os.makedirs(temp_dir, exist_ok=True)
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            file_name = f"sandesh_page_{page_number}_{timestamp}.jpg"
            file_path = os.path.join(temp_dir, file_name)

            headers = {"User-Agent": "Mozilla/5.0"}
            response = requests.get(src, headers=headers, stream=True)
            if response.status_code == 200:
                with open(file_path, "wb") as f:
                    for chunk in response.iter_content(1024):
                        f.write(chunk)
            else:
                print(f"Failed to download image: {response.status_code}", file=sys.stderr)
                return None

            browser.close()
            
            # ✅ Crop and return
            return crop_epaper_content(file_path)

        except (Error, Exception) as e:
            print(f"Playwright Error: {e}", file=sys.stderr)
            return None


def main():
    parser = argparse.ArgumentParser(description="Scrape a page from Sandesh e-paper (high-res direct image).")
    parser.add_argument("--url", required=True, help="The full URL of the e-paper (e.g., https://sandesh.com/epaper/ahmedabad?date=2025-10-26).")
    parser.add_argument("--page", required=True, type=int, help="The page number to scrape (starting from 1).")
    parser.add_argument("--delay", type=int, default=5, help="Extra wait time (in seconds) for image to load fully.")
    args = parser.parse_args()
    
    final_image_path = capture_screenshot(args.url, args.page, delay=args.delay)
    
    if final_image_path:
        print(final_image_path)
    else:
        print("Failed to scrape the requested page.", file=sys.stderr)


if __name__ == "__main__":
    main()
