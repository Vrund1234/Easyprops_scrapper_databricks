# C:\Users\Devstree\Desktop\scraping-ads\keep-alive.py
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from datetime import datetime
import time

options = Options()
# Use the same Linux path to the profile
options.add_argument("user-data-dir=/app/DivyaBaskarChromeProfile")
# options.add_argument("--headless")
options.add_argument("--no-sandbox")
options.add_argument("--disable-dev-shm-usage")
options.add_argument("--disable-gpu")
options.add_argument("--window-size=1920,1080")

print(f"[{datetime.now()}] --- Running keep-alive script...")

try:
    driver = webdriver.Chrome(options=options)
    driver.get("https://www.divyabhaskar.co.in/epaper/detail-page/ahmedabad-botad/65/2025-09-19?pid=1")
    time.sleep(5) # Wait for page to potentially load/run JS
    print(f"[{datetime.now()}] --- Successfully accessed '{driver.title}' to keep session alive.")
    driver.quit()
except Exception as e:
    print(f"[{datetime.now()}] --- An error occurred in keep-alive script: {e}")

print(f"[{datetime.now()}] --- Keep-alive script finished. ---")