from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.options import Options
import time, os, base64, argparse, sys
from datetime import datetime

def create_divya_bhaskar_driver():
    chrome_options = Options()
    profile_dir = os.path.join(os.getcwd(), "Browser_Profiles/chrome_profile_divya_bhaskar")
    chrome_options.add_argument(f"--user-data-dir={profile_dir}")
    chrome_options.add_argument("--start-maximized")
    chrome_options.add_argument("--disable-blink-features=AutomationControlled")
    return webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=chrome_options)

def extract_blob_image(driver) -> str | None:
    time.sleep(5)
    print("Extracting blob image...")
    blob_data_url = driver.execute_script('''
        return new Promise(async (resolve) => {
            const imgs = Array.from(document.querySelectorAll('img[src^="blob:"]'));
            if (imgs.length === 0) return resolve(null);
            const largest_img = imgs.reduce((a, b) => (a.naturalWidth * a.naturalHeight > b.naturalWidth * b.naturalHeight) ? a : b);
            const response = await fetch(largest_img.src);
            const blob = await response.blob();
            const reader = new FileReader();
            reader.onloadend = () => resolve(reader.result);
            reader.readAsDataURL(blob);
        });
    ''')
    if blob_data_url and blob_data_url.startswith('data:image/'):
        img_data = base64.b64decode(blob_data_url.split(',')[1])
        output_dir = "scraped_images"
        os.makedirs(output_dir, exist_ok=True)
        path = os.path.join(output_dir, f"divyabhaskar_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png")
        with open(path, 'wb') as f: f.write(img_data)
        return path
    return None

def capture_screenshot(url: str) -> str | None:
    driver = None
    try:
        driver = create_divya_bhaskar_driver()
        driver.get(url)
        if "login" in driver.current_url or "account" in driver.current_url:
            print("Login required. Please complete login in the browser window. The script will wait...", file=sys.stderr)
            WebDriverWait(driver, 120).until_not(lambda d: "login" in d.current_url or "account" in d.current_url)
            driver.get(url)
            time.sleep(5)
        extracted_path = extract_blob_image(driver)
        if not extracted_path:
            print("Blob extraction failed, taking fallback screenshot.", file=sys.stderr)
            path = os.path.join("scraped_images", f"divyabhaskar_fallback_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png")
            driver.save_screenshot(path)
            return path
        return extracted_path
    except Exception as e:
        print(f"Error processing Divya Bhaskar URL: {e}", file=sys.stderr)
        return None
    finally:
        if driver: driver.quit()

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    args = parser.parse_args()
    image_path = capture_screenshot(args.url)
    if image_path:
        print(image_path)