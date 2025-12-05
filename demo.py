import requests
import os
from urllib.parse import urlparse, parse_qs, urlencode

def main():
    base_url = "https://resize-img.sandesh.com/epapercdn.sandesh.com/epaper/2025/12/05/37660-1764892542-10.jpg"

    # Ask user for integer
    try:
        width = int(input("Enter width (integer): ").strip())
    except ValueError:
        print("Bro, that ain't an integer 💀")
        return

    # Append query param
    final_url = f"{base_url}?w={width}"
    print(f"\nFetching: {final_url}")

    # Download image
    response = requests.get(final_url, stream=True)

    if response.status_code != 200:
        print(f"Failed! Status code: {response.status_code}")
        return

    # Extract filename
    file_extension = os.path.splitext(base_url)[1]
    output_filename = f"downloaded_image{file_extension}"

    # Save image
    with open(output_filename, "wb") as file:
        for chunk in response.iter_content(1024):
            file.write(chunk)

    print(f"\nImage saved as: {output_filename}")

if __name__ == "__main__":
    main()
