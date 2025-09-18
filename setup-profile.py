# C:\Users\Devstree\Desktop\scraping-ads\setup-profile.py
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
import time

options = Options()
# IMPORTANT: Use the Linux path that will exist INSIDE the container
options.add_argument("user-data-dir=/app/DivyaBaskarChromeProfile")
options.add_argument("--disable-blink-features=AutomationControlled")
# The next two lines are needed to run Chrome as root inside a VNC session in Docker
options.add_argument("--no-sandbox")
options.add_argument("--disable-dev-shm-usage")

print("Starting Chrome for manual login...")
driver = webdriver.Chrome(options=options)

driver.get("https://www.divyabhaskar.co.in/epaper/")

print("\n" + "="*50)
print("A Chrome window is open on your VNC desktop.")
print("Please log in to the website now.")
print("Once logged in, you can close the browser window and stop this script (Ctrl+C).")
print("="*50 + "\n")

try:
    # Keep script alive for 10 minutes to give you time to log in
    time.sleep(600)
    print("Timer finished. Exiting.")
except KeyboardInterrupt:
    print("\nScript interrupted by user. Exiting.")

driver.quit()