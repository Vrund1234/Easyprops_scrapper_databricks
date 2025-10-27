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
    from playwright.sync_api import TimeoutError

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                device_scale_factor=2.0
            )
            page = context.new_page()

            print(f"🌐 Navigating to {url}")
            page.goto(url, timeout=120000)
            page.wait_for_load_state("domcontentloaded")

            # ✅ Wait for the loader or spinner to disappear (if exists)
            try:
                page.wait_for_selector(".loader, .loading", state="detached", timeout=15000)
            except TimeoutError:
                print("⚠️ Loader not detected or took too long, continuing anyway...")

            # ✅ Scroll slowly to trigger lazy-loading
            for i in range(10):
                page.mouse.wheel(0, 1000)
                page.wait_for_timeout(1000)

            # ✅ Retry finding image thumbnails
            for attempt in range(5):
                images = page.locator("img.epaper-news-img").all()
                if len(images) > 0:
                    break
                print(f"⏳ Waiting for thumbnails... attempt {attempt + 1}")
                page.wait_for_timeout(2000)

            print(f"🖼️ Found {len(images)} image(s) on page")

            if not images:
                print("❌ No 'img.epaper-news-img' elements found. The site layout might have changed.")
                browser.close()
                return None

            if page_number > len(images):
                print(f"⚠️ Page number {page_number} is out of range (only {len(images)} found)")
                browser.close()
                return None

            # ✅ Open zoom modal
            images[page_number - 1].click()
            page.wait_for_timeout(4000)

            # ✅ Handle zoom button
            zoom_button = page.locator("a.new_zoom")
            if zoom_button.count() > 0:
                zoom_button.first.click()
                page.wait_for_timeout(3000)

            # ✅ Wait for high-quality modal image
            try:
                page.wait_for_selector("img.epaper-zoom-modal-page", timeout=15000)
            except TimeoutError:
                print("⚠️ Zoom modal image not found. Retrying scroll...")
                page.mouse.wheel(0, 1000)
                page.wait_for_timeout(3000)

            high_quality_img = page.locator("img.epaper-zoom-modal-page")
            if high_quality_img.count() == 0:
                print("❌ No zoomed image found.")
                browser.close()
                return None

            src = high_quality_img.first.get_attribute("src")
            if not src:
                print("❌ Zoom image src attribute missing.")
                browser.close()
                return None

            # ✅ Download the image
            temp_dir = "temp_screenshots"
            os.makedirs(temp_dir, exist_ok=True)
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            file_name = f"sandesh_page_{page_number}_{timestamp}.jpg"
            file_path = os.path.join(temp_dir, file_name)

            import requests
            headers = {"User-Agent": "Mozilla/5.0"}
            print(f"📥 Downloading {src}")
            response = requests.get(src, headers=headers, stream=True)
            if response.status_code == 200:
                with open(file_path, "wb") as f:
                    for chunk in response.iter_content(1024):
                        f.write(chunk)
            else:
                print(f"❌ Failed to download image: HTTP {response.status_code}")
                browser.close()
                return None

            browser.close()
            return crop_epaper_content(file_path)

        except Exception as e:
            print(f"Playwright Error: {e}", file=sys.stderr)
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