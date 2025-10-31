from playwright.sync_api import sync_playwright, Error
from PIL import Image
import os
from datetime import datetime
import argparse
import sys
from typing import Optional

def crop_epaper_content(image_path):
    try:
        with Image.open(image_path) as img:
            width, height = img.size
            top_crop = int(height * 0.05)
            bottom_crop = int(height * 0.95)
            left_crop = int(width * 0.06)
            right_crop = int(width * 0.94)
            crop_box = (left_crop, top_crop, right_crop, bottom_crop)
            cropped_img = img.crop(crop_box)
            
            base_name, extension = os.path.splitext(image_path)
            output_dir = "scraped_images"
            os.makedirs(output_dir, exist_ok=True)
            cropped_path = os.path.join(output_dir, f"{os.path.basename(base_name)}_cropped{extension}")
            
            cropped_img.save(cropped_path)
            
            if os.path.exists(image_path):
                os.remove(image_path)
            return cropped_path
    except Exception as e:
        print(f"Error in crop_epaper_content: {e}", file=sys.stderr)
        return None

def capture_screenshot(url: str, page_number: int) -> Optional[str]:
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1920, "height": 1080})
            page = context.new_page()
            page.goto(url, timeout=60000)

            # Wait for any valid epaper image
            page.wait_for_selector("img[class*='epaper']", timeout=30000)

            images = page.locator("img[class*='epaper']").all()
            if not images:
                raise ValueError("No e-paper images found on page.")

            if page_number > len(images):
                page_number = len(images)

            img = images[page_number - 1]
            src = img.get_attribute("src")

            if not src:
                raise ValueError("Image source not found.")

            # Download the image
            temp_dir = "temp_screenshots"
            os.makedirs(temp_dir, exist_ok=True)
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            file_name = f"sandesh_page_{page_number}_{timestamp}.jpg"
            file_path = os.path.join(temp_dir, file_name)

            import requests
            response = requests.get(src, headers={"User-Agent": "Mozilla/5.0"}, stream=True)
            if response.status_code == 200:
                with open(file_path, "wb") as f:
                    for chunk in response.iter_content(1024):
                        f.write(chunk)
            else:
                raise Exception(f"Failed to download image: {response.status_code}")

            browser.close()
            return crop_epaper_content(file_path)

        except Exception as e:
            print(f"❌ Playwright Error: {e}", file=sys.stderr)
            return None



def main():
    parser = argparse.ArgumentParser(description="Scrape a page from Sandesh e-paper.")
    parser.add_argument("--url", required=True, help="The full URL of the e-paper.")
    parser.add_argument("--page", required=True, type=int, help="The page number to scrape.")
    args = parser.parse_args()
    
    final_image_path = capture_screenshot(args.url, args.page)
    
    if final_image_path:
        print(final_image_path)

if __name__ == "__main__":
    main()