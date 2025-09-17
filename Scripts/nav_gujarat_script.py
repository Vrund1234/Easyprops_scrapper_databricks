from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.options import Options
from PIL import Image
import io
import os
import time
import argparse
import sys
from datetime import datetime

def capture_nav_gujarat_page(url: str, page_num: int) -> str | None:
    chrome_options = Options()
    chrome_options.add_argument("--headless=new")
    chrome_options.add_argument("--window-size=4096,2160")
    chrome_options.add_argument("--force-device-scale-factor=3")
    chrome_options.add_argument("--disable-gpu")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--enable-unsafe-swiftshader")
    chrome_options.add_experimental_option('excludeSwitches', ['enable-logging'])

    driver = None
    try:
        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=chrome_options)
        
        driver.get(url)
        time.sleep(15)

        driver.execute_cdp_cmd('Emulation.setDefaultBackgroundColorOverride', 
                             {'color': {'r': 255, 'g': 255, 'b': 255, 'a': 255}})
        
        script = """
        document.querySelectorAll('header,footer,.toolbar,.controls,nav,.menu,.zoom-buttons').forEach(el => el.remove());
        const body = document.body, html = document.documentElement;
        const width = Math.max(body.scrollWidth, body.offsetWidth, html.clientWidth, html.scrollWidth, html.offsetWidth);
        const height = Math.max(body.scrollHeight, body.offsetHeight, html.clientHeight, html.scrollHeight, html.offsetHeight);
        const pageContainer = document.querySelector('.page-image, .pageImage, #pageImage');
        let rect = pageContainer ? pageContainer.getBoundingClientRect() : null;
        if (!rect) {
            const images = Array.from(document.getElementsByTagName('img'));
            const mainImage = images.find(img => img.getBoundingClientRect().width > 800 || img.getBoundingClientRect().height > 800);
            if (mainImage) rect = mainImage.getBoundingClientRect();
        }
        return {
            found: !!rect, x: rect ? rect.left : 0, y: rect ? rect.top : 0,
            width: rect ? rect.width : 0, height: rect ? rect.height : 0,
            pageWidth: width, pageHeight: height
        };
        """
        result = driver.execute_script(script)
        
        if result and result.get('found'):
            driver.set_window_size(int(result['pageWidth']), int(result['pageHeight']))
            time.sleep(1)
            screenshot = driver.get_screenshot_as_png()
            with Image.open(io.BytesIO(screenshot)) as img:
                full_width, full_height = img.width, img.height
                scale_x = full_width / driver.execute_script('return window.innerWidth')
                scale_y = full_height / driver.execute_script('return window.innerHeight')
                x = int(result['x'] * scale_x)
                y = int(result['y'] * scale_y)
                width = int(result['width'] * scale_x)
                height = int(result['height'] * scale_y)
                padding = 10
                x1, y1 = max(0, x - padding), max(0, y - padding)
                x2, y2 = min(full_width, x + width + padding), min(full_height, y + height + padding)
                
                cropped = img.crop((x1, y1, x2, y2))
                
                output_folder = "scraped_images"
                os.makedirs(output_folder, exist_ok=True)
                output_file = os.path.join(output_folder, f"navgujarat_{page_num}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png")
                cropped.save(output_file, 'PNG')
                return output_file
                
        print("Could not find main page image using the advanced script.", file=sys.stderr)
        return None
    except Exception as e:
        print(f"Failed to capture Nav Gujarat Samay: {e}", file=sys.stderr)
        return None
    finally:
        if driver:
            driver.quit()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scrape a page from Nav Gujarat Samay e-paper.")
    parser.add_argument("--url", required=True, help="The full URL of the e-paper page.")
    parser.add_argument("--page", type=int, default=1, help="The page number for filename context.")
    args = parser.parse_args()
    
    image_path = capture_nav_gujarat_page(args.url, args.page)
    if image_path:
        print(image_path)