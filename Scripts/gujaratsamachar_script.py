import requests
from bs4 import BeautifulSoup
import os
import argparse
import sys
from datetime import datetime

def capture_gujarat_samachar(url: str, page_num: int) -> str | None:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
    }
    
    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        
        img_tags = soup.find_all("img")
        main_image_url = None
        
        for img in img_tags:
            src = img.get("src") or img.get("data-src")
            if src:
                full_url = requests.compat.urljoin(url, src)
                
                if (
                    full_url.endswith(".jpg") and
                    "epaperstatic.gujaratsamachar.com/epaper/" in full_url and
                    "thumbnail" not in full_url.lower()
                ):
                    main_image_url = full_url
                    break
        
        if not main_image_url:
            print("Could not find a valid high-resolution e-paper image URL on the page.", file=sys.stderr)
            return None

        output_folder = "scraped_images"
        os.makedirs(output_folder, exist_ok=True)
        filename = f"gujaratsamachar_{page_num}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
        filepath = os.path.join(output_folder, filename)
        
        img_data = requests.get(main_image_url, headers=headers).content
        with open(filepath, 'wb') as f:
            f.write(img_data)
        
        return filepath

    except requests.exceptions.RequestException as e:
        print(f"Network error while scraping Gujarat Samachar: {e}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"An unexpected error occurred: {e}", file=sys.stderr)
        return None

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scrape a page from Gujarat Samachar e-paper.")
    parser.add_argument("--url", required=True, help="The full URL of the e-paper page.")
    parser.add_argument("--page", type=int, default=1, help="The page number for filename context.")
    args = parser.parse_args()
    
    image_path = capture_gujarat_samachar(args.url, args.page)
    
    if image_path:
        print(image_path)