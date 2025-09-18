# scraper.py
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
import time


def scrape_epaper_page(url):
    """
    Launches Chrome with the authenticated profile and scrapes the given e-paper URL.
    """
    options = Options()
    # -- Use the same authenticated profile
    options.add_argument("user-data-dir=/app/DivyaBaskarChromeProfile")
    options.add_argument("--disable-blink-features=AutomationControlled")

    # --- CRITICAL FIX: Add these headless options ---
    # options.add_argument("--headless")
    options.add_argument("--no-sandbox") # Required to run as root in Docker
    options.add_argument("--disable-dev-shm-usage") # Overcomes resource constraints
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1920,1080")
    # --- END OF FIX ---

    driver = webdriver.Chrome(options=options)

    print(f"Navigating to: {url}")
    driver.get(url)

    # -- IMPORTANT: Wait for the page to load completely. E-paper sites can be slow.
    print("Page loaded. Waiting 10 seconds for all elements to render...")
    time.sleep(10)

    print(f"Successfully accessed page with title: '{driver.title}'")

    try:
        page_html = driver.page_source
        print(f"Successfully retrieved page HTML. Length: {len(page_html)} characters.")
    except Exception as e:
        print(f"Could not get page source. Error: {e}")

    driver.quit()

# --- Main execution ---
if __name__ == "__main__":
    # This is the URL you want to scrape. You can change this as needed.
    target_url = "https://www.divyabhaskar.co.in/epaper/detail-page/ahmedabad/12/2025-09-17?pid=14"
    scrape_epaper_page(target_url)