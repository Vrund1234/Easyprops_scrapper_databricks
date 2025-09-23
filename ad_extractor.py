import pandas as pd
import numpy as np
import os
import tempfile
import time
import random
from typing import Optional, List, Dict, Tuple
from pydantic import BaseModel
import google.generativeai as genai
import pyodbc
from datetime import date, datetime
from dotenv import load_dotenv
# from config import DB_CONN_STR
import logging
import requests
import imagehash

import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Configure logger
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger(__name__)

load_dotenv()

#
# DB_CONN_STR = (
#     "DRIVER=ODBC Driver 18 for SQL Server;"
#     "SERVER=13.204.146.209,1433;"
#     "DATABASE=OrganicProps;"
#     "UID=sa;"
#     "PWD=Easyprops@2025;"
#     "Encrypt=No;"
#     "TrustServerCertificate=yes;"
# )
# DB_CONN_STR = (
#     "DRIVER=ODBC Driver 18 for SQL Server;"
#     "SERVER=14.195.74.86,1434;"
#     "DATABASE=OrganicProps_Latest_Stage;"
#     "UID=sa;"
#     "PWD=iBl@2017@;"
#     "Encrypt=No;"
#     "TrustServerCertificate=yes;"
# )

db_server = os.getenv("DB_SERVER")
db_name = os.getenv("DB_NAME")
db_user = os.getenv("DB_USER")
db_password = os.getenv("DB_PASSWORD")
db_encrypt = os.getenv("DB_ENCRYPT", "No")  # Default to "No" if not set
db_trust_cert = os.getenv("DB_TRUST_CERT", "yes")  # Default to "yes" if not set

DB_CONN_STR = (
    f"DRIVER={{ODBC Driver 18 for SQL Server}};"
    f"SERVER={db_server},1433;"
    f"DATABASE={db_name};"
    f"UID={db_user};"
    f"PWD={db_password};"
    f"Encrypt={db_encrypt};"
    f"TrustServerCertificate={db_trust_cert};"
)


# -------------------------------
# DB Connection Checker
# -------------------------------
def check_db_connection() -> bool:
    """
    Test database connection using DB_CONN_STR.
    Returns True if connection is successful, else False.
    """
    conn = None
    try:
        conn = pyodbc.connect(DB_CONN_STR, timeout=180)
        logger.info("✅ Database connection successful.")
        return True
    except Exception as e:
        logger.info(f"❌ Database connection failed: {e}")
        return False
    finally:
        if conn:
            conn.close()


# Run this once before starting pipeline
if not check_db_connection():
    raise RuntimeError("Cannot proceed: Database connection failed.")

GENAI_KEYS = [k.strip() for k in os.getenv("GENAI_KEYS", "").split(",") if k.strip()]
if not GENAI_KEYS:
    raise RuntimeError("❌ No Gemini API keys found in .env (expected GENAI_KEYS=key1,key2,...)")


# -------------------------------
# Token Usage Logger
# -------------------------------
class TokenLogger:
    def __init__(self):
        self.total_requests = 0
        self.total_tokens = 0

    def log_request(self):
        self.total_requests += 1

    def log_tokens(self, tokens: int):
        self.total_tokens += tokens

    def reset(self):
        self.total_requests = 0
        self.total_tokens = 0

    def get_summary(self) -> Dict:
        return {
            "requests": self.total_requests,
            "tokens": self.total_tokens,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }


# -------------------------------
# Gemini Manager
# -------------------------------
class GeminiManager:
    def __init__(self, keys: List[str]):
        self.keys = keys
        self.index = 0
        self.model = None
        self.token_logger = TokenLogger()
        self.set_key(self.keys[self.index])

    def extract_tokens_from_response(self, resp) -> int:
        try:
            if hasattr(resp, "usage_metadata") and resp.usage_metadata:
                return resp.usage_metadata.total_token_count
        except Exception:
            pass
        if hasattr(resp, "text") and resp.text:
            return len(resp.text.split())
        return 0

    def set_key(self, key: str):
        try:
            genai.configure(api_key=key)
            self.model = genai.GenerativeModel("gemini-2.5-pro", generation_config={"temperature": 0})
            # resp = self.model.generate_content(["Hello"])
            # self.token_logger.log_request()
            # self.token_logger.log_tokens(self.extract_tokens_from_response(resp))
            # if resp.candidates and len(resp.candidates) > 0:
            logger.info(f"✅ Using Gemini key: {key[:8]}...")
            return True
        except Exception as e:
            logger.error(f"❌ Failed key {key[:12]}...: {e}")
            return False

    def rotate_key(self):
        self.index = (self.index + 1) % len(self.keys)
        key = self.keys[self.index]
        logger.info(f"🔄 Switching to next Gemini key: {key[:8]}...")
        if not self.set_key(key):
            for k in self.keys:
                if self.set_key(k):
                    return
            raise RuntimeError("❌ No valid Gemini API keys available!")

    def safe_generate(self, prompt, retries=8):
        for attempt in range(1, retries + 1):
            try:
                response = self.model.generate_content(prompt)
                self.token_logger.log_request()
                self.token_logger.log_tokens(self.extract_tokens_from_response(response))
                return response
            except Exception as e:
                err_str = str(e).lower()
                if any(msg in err_str for msg in ["quota", "limit", "429", "500", "invalid api key"]):
                    self.rotate_key()
                    wait = 2 * attempt + random.randint(1, 3)
                    time.sleep(wait)
                else:
                    raise
        raise RuntimeError("❌ Gemini API failed after max retries and key rotations.")


# -------------------------------
# Pydantic Model
# -------------------------------
class ClassifiedAd(BaseModel):
    Type: Optional[str]
    Value: Optional[str]
    UOM: Optional[str]
    Address: Optional[str]
    City: Optional[str]
    Locality: Optional[str]
    Contact_Number_1: Optional[str]
    Contact_Number_2: Optional[str]
    Contact_Number_3: Optional[str]
    Contact_Number_4: Optional[str]
    Property_For: Optional[str]
    Author_Name: Optional[str]
    Newspaper_Date: Optional[str]
    Page_No: Optional[int]


OUTPUT_DIR = os.path.join(os.getcwd(), "output_ads")
os.makedirs(OUTPUT_DIR, exist_ok=True)


# -------------------------------
# Image Segmentation Dispatcher
# -------------------------------
def segment_image(image_path: str, author_name: str) -> List[str]:
    """
    Segment classified ads differently depending on newspaper (author_name).
    """
    if author_name.lower() == "gujarat samachar":
        return segment_gujarat_samachar(image_path)
    elif author_name.lower() == "sandesh":
        return segment_sandesh(image_path, debug=True)
    elif author_name.lower() == "divya bhaskar":
        return segment_divya_bhaskar(image_path)
    else:
        return segment_default(image_path)

def pick_valid_numbers(text: str) -> List[str]:
    """
    Return valid phone numbers from a block.
    - Handles formats like 'M 9408585068', 'Mo: 94085-85068', 'Mob. 9408585068', 'મો 9408585068'
    - If multiple numbers exist, keep them all (same ad).
    - If numbers appear *before* property keywords, treat them as spillover and drop.
    """
    # Normalize Gujarati digits into English
    guj_to_eng_map = str.maketrans("૦૧૨૩૪૫૬૭૮૯", "0123456789")
    text = text.translate(guj_to_eng_map)

    # Property keywords (mark the start of the ad)
    property_keywords = ["વેચાણ", "વેચાય", "ભાડે", "sale", "rent"]
    kw_positions = [text.find(kw) for kw in property_keywords if kw in text]
    kw_start = min(kw_positions) if kw_positions else 0

    # Regex to catch numbers with optional labels
    PHONE_LABELS = r"(?:M|m|mo|mob|mobile|મો|મોબાઈલ|મોબ)\.?:?\s*"
    pattern = rf"(?:{PHONE_LABELS})?((?:\d[\s\-]?){10})"

    clean_numbers = []
    for match in re.finditer(pattern, text, flags=re.IGNORECASE):
        raw = match.group(1)
        cleaned = "".join(re.findall(r"\d", raw))
        if len(cleaned) == 10 and cleaned[0] in "6789":
            if match.start() >= kw_start:
                clean_numbers.append(cleaned)

    # If nothing survived filtering → fallback to last number
    if not clean_numbers:
        last_match = re.findall(r"(?:\d[\s\-]?){10}", text)
        if last_match:
            last_num = "".join(re.findall(r"\d", last_match[-1]))
            if len(last_num) == 10:
                return [last_num]

    return clean_numbers



def segment_divya_bhaskar(image_path: str) -> List[str]:
    """
    Hybrid segmentation for Divya Bhaskar newspaper.
    - Classifieds are dense text columns + bigger rectangular ads.
    - Approach:
      1. Detect vertical columns
      2. Split columns into smaller horizontal ad blocks
      3. Save each block as separate image
    """
    try:
        img = cv2.imread(image_path)
        if img is None:
            return []

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        # Step 1: Adaptive thresholding for cleaner text blocks
        thresh = cv2.adaptiveThreshold(
            gray, 255,
            cv2.ADAPTIVE_THRESH_MEAN_C,
            cv2.THRESH_BINARY_INV, 25, 15
        )

        # Step 2: Detect vertical column regions
        col_sums = np.sum(thresh, axis=0)
        col_threshold = np.max(col_sums) * 0.12
        cols = np.where(col_sums > col_threshold)[0]

        if len(cols) == 0:
            return []

        positions, start = [], cols[0]
        for i in range(1, len(cols)):
            if cols[i] - cols[i - 1] > 25:  # gap → new column
                end = cols[i - 1]
                if end - start > 120:  # wide enough
                    positions.append((start, end))
                start = cols[i]
        end = cols[-1]
        if end - start > 120:
            positions.append((start, end))

        pil_img = Image.open(image_path)
        paths = []

        # Step 3: For each column → detect horizontal blocks
        for cidx, (x1, x2) in enumerate(positions):
            col_img = thresh[:, x1:x2]
            row_sums = np.sum(col_img, axis=1)
            row_threshold = np.max(row_sums) * 0.1
            rows = np.where(row_sums > row_threshold)[0]

            if len(rows) == 0:
                continue

            start = rows[0]
            for i in range(1, len(rows)):
                if rows[i] - rows[i - 1] > 18:  # gap → new ad block
                    end = rows[i - 1]
                    if end - start > 40:  # tall enough
                        crop = pil_img.crop((x1, start, x2, end))
                        if crop.mode == "RGBA":
                            crop = crop.convert("RGB")
                        p = os.path.join(tempfile.gettempdir(),
                                         f"divyabhaskar_col{cidx}_{i}_{os.path.basename(image_path)}")
                        crop.save(p)
                        paths.append(p)
                    start = rows[i]
            # last block
            end = rows[-1]
            if end - start > 60:
                # Inside segment_divya_bhaskar

                # When saving crops:
                crop = pil_img.crop((x1, start, x2, end))
                if crop.mode == "RGBA":
                    crop = crop.convert("RGB")

                p = os.path.join(tempfile.gettempdir(),
                                 f"divyabhaskar_col{cidx}_{i}_{os.path.basename(image_path)}")

                crop.save(p)
                crop.close()  # <-- ✅ Close handle immediately
                # paths.append(p)
                # OCR + number filtering
                try:
                    text = pytesseract.image_to_string(Image.open(p), lang="eng+guj").lower()
                    numbers = pick_valid_numbers(text)
                    if numbers:
                        paths.append(p)
                    else:
                        os.remove(p)
                except Exception:
                    os.remove(p)

        logger.info(f"📰 Divya Bhaskar segmentation: {len(paths)} blocks extracted")
        return paths
        # return filter_property_ads(paths)

    except Exception as e:
        logger.error(f"Error during Divya Bhaskar segmentation: {e}")
        return []

def segment_default(image_path: str) -> List[str]:
    """Generic segmentation (works for Gujarat Samachar, Sandesh currently)."""
    try:
        img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
        if img is None:
            return []
        _, thresh = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        col_sums = np.sum(thresh, axis=0)
        threshold = np.max(col_sums) * 0.1
        cols = np.where(col_sums > threshold)[0]
        if len(cols) == 0:
            return []
        positions, start = [], cols[0]
        for i in range(1, len(cols)):
            if cols[i] - cols[i - 1] > 10:
                end = cols[i - 1]
                if end - start > 50:
                    positions.append((start, end))
                start = cols[i]
        end = cols[-1]
        if end - start > 50:
            positions.append((start, end))

        return crop_and_save_columns(image_path, positions)

    except Exception as e:
        logger.error(f"Error during segmentation: {e}")
        return []


def segment_gujarat_samachar(image_path: str) -> List[str]:
    """Special segmentation for Gujarat Samachar (narrow columns, more text density)."""
    return segment_default(image_path)  # current logic is good enough for GS
    # raw_files = segment_default(image_path)
    # return filter_property_ads(raw_files)


def crop_and_save_columns(image_path: str, positions, out_dir="sandesh_segments") -> List[str]:
    """
    Crops image into column segments and saves them.
    Returns list of file paths.
    """
    img = cv2.imread(image_path)
    if img is None:
        logger.error("❌ Image not found for cropping.")
        return []

    out_dir = os.path.join(OUTPUT_DIR, out_dir)
    os.makedirs(out_dir, exist_ok=True)
    output_files = []

    for idx, (start, end) in enumerate(positions):
        crop = img[:, start:end]
        out_file = os.path.join(out_dir, f"column_{idx + 1}.png")
        cv2.imwrite(out_file, crop)
        output_files.append(out_file)

    return output_files


def adaptive_threshold(gray_img):
    """
    Applies an adaptive threshold that is more robust to varying lighting
    conditions across the newspaper page than a single global threshold.
    """
    # Use a larger block size to handle variations in text density
    return cv2.adaptiveThreshold(
        gray_img, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV, 51, 15
    )


def enhance_contours(binary_img):
    """
    Uses morphological operations (dilation followed by erosion) to close gaps
    in text blocks and make ad boundaries more distinct and connected.
    """
    # A rectangular kernel helps connect elements within a text line
    kernel = np.ones((5, 5), np.uint8)
    dilated = cv2.dilate(binary_img, kernel, iterations=2)
    eroded = cv2.erode(dilated, kernel, iterations=1)
    return eroded


def detect_columns(img, approx_cols=5):
    """
    Identifies vertical columns in the newspaper image by analyzing the
    vertical projection of pixel intensities.
    """
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    thresh = adaptive_threshold(gray)

    # Sum pixels vertically to find gaps between columns
    col_sums = np.sum(thresh, axis=0)

    # Dynamically set a threshold to identify columns
    col_threshold = np.mean(col_sums) * 0.5
    cols = np.where(col_sums > col_threshold)[0]

    if not len(cols):
        return []

    # Identify column boundaries based on gaps in pixel sums
    boxes, start = [], cols[0]
    min_width = w / (approx_cols * 2)  # Heuristic for minimum column width
    gap_limit = 25  # Gap size in pixels to define a new column

    for i in range(1, len(cols)):
        if cols[i] - cols[i - 1] > gap_limit:
            end = cols[i - 1]
            if end - start > min_width:
                boxes.append((start, 0, end - start, h))
            start = cols[i]
    end = cols[-1]
    if end - start > min_width:
        boxes.append((start, 0, end - start, h))

    return boxes


def detect_ads_in_column(column_img, x_offset=0, min_height=50):
    """
    Within a single column, detects individual ads by finding horizontal
    gaps in pixel intensity.
    """
    h, w = column_img.shape[:2]
    gray = cv2.cvtColor(column_img, cv2.COLOR_BGR2GRAY)
    thresh = adaptive_threshold(gray)

    # Sum pixels horizontally to find gaps between ads
    row_sums = np.sum(thresh, axis=1)

    # Dynamically set a threshold to identify ad rows
    row_threshold = np.mean(row_sums) * 0.5
    rows = np.where(row_sums > row_threshold)[0]

    if not len(rows):
        return []

    # Identify ad boundaries based on horizontal gaps
    boxes, start = [], rows[0]
    gap_limit = 20  # Gap size in pixels to define a new ad block

    for i in range(1, len(rows)):
        if rows[i] - rows[i - 1] > gap_limit:
            end = rows[i - 1]
            if end - start > min_height:
                boxes.append((x_offset, start, w, end - start))
            start = rows[i]
    end = rows[-1]
    if end - start > min_height:
        boxes.append((x_offset, start, w, end - start))

    return boxes


def detect_property_blocks(img):
    """
    Specifically identifies blocks that are likely property sections by searching
    for common header colors (red, black) and grouping content below them.
    """
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)

    # Define ranges for red and black colors in HSV space
    mask_red1 = cv2.inRange(hsv, (0, 100, 100), (10, 255, 255))
    mask_red2 = cv2.inRange(hsv, (160, 100, 100), (180, 255, 255))
    mask_black = cv2.inRange(hsv, (0, 0, 0), (180, 255, 60))

    # Combine masks
    mask = cv2.bitwise_or(mask_red1, mask_red2)
    mask = cv2.bitwise_or(mask, mask_black)

    # Use a wide, short kernel to merge text/elements in a header into a single block
    kernel = np.ones((15, 120), np.uint8)
    dilated = cv2.dilate(mask, kernel, iterations=2)

    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    # Filter contours to get bounding boxes of headers
    boxes = [cv2.boundingRect(c) for c in contours if cv2.contourArea(c) > 500]
    # Filter by size to ensure they are plausible headers
    boxes = [b for b in boxes if b[2] > 100 and b[3] > 25]

    return sorted(boxes, key=lambda b: b[1])  # Sort by vertical position


def remove_overlapping_boxes(boxes, iou_thresh=0.6):
    """
    Removes highly overlapping boxes to de-duplicate detections from different methods.
    """
    unique_boxes = []
    boxes.sort(key=lambda b: b[2] * b[3], reverse=True)  # Sort by area

    for box in boxes:
        is_overlapping = False
        for unique_box in unique_boxes:
            # Calculate Intersection over Union (IoU)
            x_inter1 = max(box[0], unique_box[0])
            y_inter1 = max(box[1], unique_box[1])
            x_inter2 = min(box[0] + box[2], unique_box[0] + unique_box[2])
            y_inter2 = min(box[1] + box[3], unique_box[1] + unique_box[3])

            inter_area = max(0, x_inter2 - x_inter1) * max(0, y_inter2 - y_inter1)
            box_area = box[2] * box[3]
            unique_box_area = unique_box[2] * unique_box[3]

            iou = inter_area / float(box_area + unique_box_area - inter_area + 1e-6)

            if iou > iou_thresh:
                is_overlapping = True
                break

        if not is_overlapping:
            unique_boxes.append(box)

    return unique_boxes


def save_crops(img, boxes, out_dir, prefix, hash_size=16, dup_threshold=5) -> List[str]:
    """
    Crops the original image using the detected bounding boxes, saves them,
    and uses image hashing to avoid saving near-identical duplicates.
    """
    os.makedirs(out_dir, exist_ok=True)
    files = []
    seen_hashes = []

    for i, (x, y, w, h) in enumerate(boxes):
        # Ensure crop coordinates are within image bounds
        if w <= 0 or h <= 0: continue
        x, y = max(0, x), max(0, y)
        w = min(w, img.shape[1] - x)
        h = min(h, img.shape[0] - y)

        crop = img[y:y + h, x:x + w]
        if crop.size == 0: continue

        # De-duplicate using perceptual hashing
        pil_img = Image.fromarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
        hval = imagehash.phash(pil_img, hash_size=hash_size)
        if any(abs(hval - prev_hash) <= dup_threshold for prev_hash in seen_hashes):
            continue
        seen_hashes.append(hval)

        # Save the unique crop
        out_file = os.path.join(out_dir, f"{prefix}_{len(files) + 1}.png")
        success = cv2.imwrite(out_file, crop)
        # files.append(out_file)
        if success:
            files.append(out_file)
        else:
            logger.warning(f"⚠️ Failed to save crop: {out_file}")

    return files


def extract_ads_from_property_blocks(img, boxes, out_dir="sandesh_property_ads"):
    """
    Takes the bounding boxes of property *headers* and segments the area
    *below* each header until the next one begins.
    """
    h, w = img.shape[:2]
    ad_region_boxes = []
    for i, (x, y, bw, bh) in enumerate(boxes):
        # The ad content starts after the header
        y_start = y + bh
        # The ad content ends where the next header starts, or at the bottom of the page
        y_end = boxes[i + 1][1] if i + 1 < len(boxes) else h
        # Assume the ad section spans the full width of the page
        ad_region_boxes.append((0, y_start, w, y_end - y_start))

    return save_crops(img, ad_region_boxes, out_dir, "property_section")


def detect_keyword_headers(img: np.ndarray, header_keywords: List[str]) -> List[tuple]:
    """
    Detects rectangular blocks (likely headers) in an image and uses OCR
    to check if they contain specific keywords.

    Args:
        img: The input image in OpenCV format (BGR).
        header_keywords: A list of strings to search for in the headers.

    Returns:
        A list of bounding boxes (x, y, w, h) for headers that contain the keywords.
    """
    valid_header_boxes = []

    # 1. Preprocess the image to make text blocks stand out
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # Use inverse binary thresholding as we want text to be white pixels
    thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                   cv2.THRESH_BINARY_INV, 11, 2)

    # 2. Use a wide morphological kernel to connect words into a single line/block
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (40, 5))
    dilated = cv2.dilate(thresh, kernel, iterations=3)

    # 3. Find the contours of these connected blocks
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    # Compile a regex pattern from the keywords for efficient searching
    header_pattern = re.compile("|".join(header_keywords))

    # 4. Iterate through contours, filter them, and run OCR
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)

        # Filter out contours that are unlikely to be headers based on size and shape
        if w < 100 or h > 80 or w < 3 * h:  # A header should be wide and not too tall
            continue

        # Crop the potential header from the original color image for better OCR
        header_crop = img[y:y + h, x:x + w]
        if header_crop.size == 0:
            continue

        try:
            # Perform OCR on the cropped header
            pil_img = Image.fromarray(cv2.cvtColor(header_crop, cv2.COLOR_BGR2RGB))
            text = pytesseract.image_to_string(pil_img, lang="guj")

            # 5. Check if the OCR text contains any of the target keywords
            if header_pattern.search(text):
                valid_header_boxes.append((x, y, w, h))

        except Exception:
            # Ignore any errors from OCR on small, irrelevant segments
            pass

    # Return the boxes sorted by their vertical position on the page
    return sorted(valid_header_boxes, key=lambda b: b[1])


def extract_valid_numbers(text: str) -> List[str]:
    """
    Extracts and normalizes only 10-digit phone numbers (English + Gujarati).
    Returns a list of valid numbers or [] if none found.
    """
    # Normalize Gujarati digits into English digits
    guj_to_eng_map = str.maketrans("૦૧૨૩૪૫૬૭૮૯", "0123456789")
    text = text.translate(guj_to_eng_map)

    # Regex to match 10-digit numbers (allow spaces/dashes in between)
    raw_matches = re.findall(r"(?:\d[\s\-]?){10}", text)

    valid_numbers = []
    for match in raw_matches:
        # Keep only digits
        cleaned = "".join(re.findall(r"\d", match))
        if len(cleaned) == 10:
            valid_numbers.append(cleaned)

    return valid_numbers


import cv2
import numpy as np
import pytesseract
from PIL import Image
import re
import os


# Assuming other necessary imports like List, etc., are already present.

def mask_tachukdi_section(img: np.ndarray) -> np.ndarray:
    """
    Detects the 'Tachukdi' ad section using its specific title and masks it
    by filling its area with white.

    Args:
        img: The input newspaper image in OpenCV format (BGR).

    Returns:
        A new image with the 'Tachukdi' section whited out.
    """
    # Create a copy to avoid modifying the original image
    img_copy = img.copy()
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # Use inverse binary thresholding to make text stand out
    thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                   cv2.THRESH_BINARY_INV, 11, 2)

    # Use a wide kernel to merge the words in the header into a single block
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (50, 10))
    dilated = cv2.dilate(thresh, kernel, iterations=3)

    # Find contours of potential header blocks
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    # The keyword to identify the section.
    # We are looking for "ટચુકડી" (Tachukdi)
    tachukdi_keyword = "ટચુકડી"

    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)

        # Filter based on expected size of the header to optimize
        if w < 100 or h > 100:
            continue

        # Crop the potential header region for OCR
        header_crop = img[y:y + h, x:x + w]

        try:
            # Perform OCR on the crop
            pil_img = Image.fromarray(cv2.cvtColor(header_crop, cv2.COLOR_BGR2RGB))
            text = pytesseract.image_to_string(pil_img, lang="guj")

            # If the keyword is found, we've located the header
            if tachukdi_keyword in text:
                # The 'Tachukdi' section in the provided image is a large block
                # that starts from the header's top and extends to the page bottom,
                # spanning a significant width.

                # We will define the region based on the header's position.
                # Let's assume the section starts a bit left of the header
                # and extends to the right edge of the page.
                start_x = max(0, x - 50)  # A small margin to the left
                start_y = y

                # The section width extends to the right edge of the page
                end_x = img.shape[1]
                # The section height extends to the bottom of the page
                end_y = img.shape[0]

                # Draw a white rectangle over this entire area in the copied image
                cv2.rectangle(img_copy, (start_x, start_y), (end_x, end_y), (255, 255, 255), -1)

                logger.info(f"✅ 'Tachukdi' section found and masked at [{start_x}, {start_y}, {end_x}, {end_y}]")
                # Once we've found and masked it, we can stop searching.
                return img_copy

        except Exception as e:
            # Ignore OCR errors on irrelevant parts
            pass

    logger.info("⚠️ 'Tachukdi' section header not found. Proceeding with the original image.")
    return img_copy  # Return the original if the section wasn't found


def segment_sandesh(image_path: str, debug: bool = True) -> List[str]:
    """
    A hybrid segmentation approach for 'Sandesh' newspaper that finds ads in
    standard columns and under specific keyword-based headers.

    1. Detects ads in general classified columns.
    2. Finds headers containing specific Gujarati keywords (e.g., "વેચાય છે", "વેચાણ માટે", "ભાડે છે", "ભાડે આપવું છે)
       using OCR and extracts the entire section below them.
    3. Combines and de-duplicates all found ad segments.
    4. Do not takes ads if they do not have 10 digits phone number.
    """
    # Define the keywords to look for in the headers
    HEADER_KEYWORDS = ["વેચાય છે", "વેચાણ માટે", "ભાડે છે", "ભાડે આપવું છે"]

    try:
        original_img = cv2.imread(image_path)
        if original_img is None:
            logger.error(f"❌ Image not found at path: {image_path}")
            return []

        all_boxes = []

        logger.info("Searching for and masking the 'Tachukdi' ad section...")
        img = mask_tachukdi_section(original_img)

        # --- Method 1: Column-based segmentation (to catch standard classifieds) ---
        logger.info("Running column-based segmentation...")
        column_boxes = detect_columns(img)
        ad_boxes_from_columns = []
        for (x, y, w, h) in column_boxes:
            column_img = img[y:y + h, x:x + w]
            ads_in_col = detect_ads_in_column(column_img, x_offset=x)
            ad_boxes_from_columns.extend(ads_in_col)
        all_boxes.extend(ad_boxes_from_columns)
        logger.info(f"Found {len(ad_boxes_from_columns)} potential ads from columns.")

        # --- Method 2: Keyword Header Segmentation (New Logic) ---
        logger.info("Running keyword header segmentation...")
        # This is the new call to the OCR-based header detector
        property_header_boxes = detect_keyword_headers(img, HEADER_KEYWORDS)

        h_img, w_img = img.shape[:2]
        ad_boxes_from_headers = []
        for i, (x, y, bw, bh) in enumerate(property_header_boxes):
            # The ad content starts after the header
            y_start = y + bh
            # The content ends where the next header starts, or at the bottom of the page
            y_end = property_header_boxes[i + 1][1] if i + 1 < len(property_header_boxes) else h_img
            # Create a single large box for the entire content region below the header
            ad_boxes_from_headers.append((0, y_start, w_img, y_end - y_start))
        all_boxes.extend(ad_boxes_from_headers)
        logger.info(f"Found {len(ad_boxes_from_headers)} ad sections from keyword headers.")

        # --- Combine, De-duplicate, and Save ---
        logger.info("Removing overlapping boxes...")
        final_boxes = remove_overlapping_boxes(all_boxes, iou_thresh=0.5)

        logger.info(f"Saving {len(final_boxes)} final cropped ad segments...")
        # output_dir = os.path.join(tempfile.gettempdir(), f"sandesh_segments_{os.path.basename(image_path)}")
        # ✅ fixed
        base_name = os.path.splitext(os.path.basename(image_path))[0]
        output_dir = os.path.join(tempfile.gettempdir(), f"sandesh_segments_{base_name}")
        all_files = save_crops(img, final_boxes, output_dir, "ad")

        filtered_files = []
        for f in all_files:
            try:
                text = pytesseract.image_to_string(Image.open(f), lang="eng+guj").lower()

                # Extract only valid 10-digit numbers
                numbers = extract_valid_numbers(text)

                if not numbers:
                    logger.info(f"⏭️ Skipping block without valid 10-digit phone number: {os.path.basename(f)}")
                    # os.remove(f)
                    all_files.remove(f)
                    os.remove(f)
                    continue

                # ✅ Keep valid ad
                filtered_files.append(f)

            except Exception as e:
                logger.warning(f"⚠️ OCR/number check failed for {f}: {e}")
                continue

        # --- Debug Visualization ---
        if debug:
            debug_img = img.copy()
            # Draw detected keyword headers in RED
            for (x, y, w, h) in property_header_boxes:
                cv2.rectangle(debug_img, (x, y), (x + w, y + h), (0, 0, 255), 3)
            # Draw the final selected boxes for cropping in BLUE
            for (x, y, w, h) in final_boxes:
                cv2.rectangle(debug_img, (x, y), (x + w, y + h), (255, 0, 0), 5)

            # ✅ Save debug image inside "sandesh_img" folder
            debug_dir = os.path.join(OUTPUT_DIR, "sandesh_debug")
            os.makedirs(debug_dir, exist_ok=True)

            debug_filename = os.path.join(debug_dir, f"sandesh_debug_{os.path.basename(image_path)}.png")

            # debug_filename = f"sandesh_debug_{os.path.basename(image_path)}.png"
            cv2.imwrite(debug_filename, debug_img)
            logger.info(f"Debug image saved as '{debug_filename}'. Red=Keyword Headers, Blue=Final Ad Sections.")

        logger.info(f"Segmentation complete. Found {len(all_files)} potential ad segments.")
        return all_files


    except Exception as e:
        logger.error(f"An error occurred in segment_sandesh: {e}", exc_info=True)
        return []


# -------------------------------
# Pre-filter images before Gemini
# -------------------------------
PROPERTY_KEYWORDS = [
    "flat", "plot", "land", "bungalow", "shop", "office", "warehouse",
    "row house", "tenament", "agricultural", "residential", "commercial",
    "ફ્લેટ", "પ્લોટ", "જમીન", "બંગલો", "દુકાન", "ઓફિસ", "વેરહાઉસ",
    "રો હાઉસ", "ટેનામેન્ટ", "કૃષિ", "રહેણાંક", "વાણિજ્યિક", "ગોડાઉન", "શેડ", "ફેક્ટરી", "ઇન્ડસ્ટ્રીયલ", "ગોદામ"
    # Residential types
                                                                                                        r"\bFlat\b",
    r"\bApartment\b", r"\bTenament\b", r"\bHouse\b", r"\bRow House\b",
    r"\bVilla\b", r"\bBungalow\b", r"\bPenthouse\b", r"\bStudio\b",
    r"\b1\s?BHK\b", r"\b2\s?BHK\b", r"\b3\s?BHK\b", r"\b4\s?BHK\b", r"\bBHK\b",
    r"\bBedroom\b", r"\bRooms?\b",

    # Land / plots
    r"\bPlot\b", r"\bResidential Plot\b", r"\bCommercial Plot\b",
    r"\bAgricultural Land\b", r"\bLand\b", r"\bSite\b", r"\bParcel\b",
    r"\bFarm Land\b", r"\bFarmhouse\b",

    # Commercial
    r"\bShop\b", r"\bShowroom\b", r"\bOffice\b", r"\bCabin\b",
    r"\bCommercial\b", r"\bWarehouse\b", r"\bGodown\b", r"\bIndustrial\b",
    r"\bFactory\b", r"\bShed\b", r"\bBuilding\b", r"\bComplex\b",
]

INTENT_KEYWORDS = [
    "for sale", "on sale", "sale", "available for sale", "offer for sale",
    "for rent", "to let", "on rent", "lease", "available on lease",
    "outright", "resale", "booking open", "possession soon",
    "ready to move", "under construction",

    # Gujarati
    "વેચાય", "વેચાણ", "ભાડે", "મકાન વેચાણ", "પ્લોટ વેચાણ",
    "મકાન ભાડે", "જગ્યા ભાડે", "ભાડે આપવું", "ભાડે છે", "વેચાણ માટે",
]

# -------------------------------
# Classified Section + Property Check
# -------------------------------

CLASSIFIED_KEYWORDS = [
    "classified", "classifid", "ક્લાસિફાઇડ", "ક્લાસીફાઇડ"
]


def filter_property_ads(crop_paths: List[str]) -> List[str]:
    valid_files = []
    for f in crop_paths:
        try:
            text = pytesseract.image_to_string(Image.open(f), lang="eng+guj").lower()

            # Must contain property-related keywords
            if not any(kw in text for kw in PROPERTY_KEYWORDS):
                continue

            # Must contain intent keywords
            if not any(kw in text for kw in INTENT_KEYWORDS):
                continue

            # --- Phone number extraction ---
            # English 10-digit numbers
            eng_numbers = re.findall(r"\d{10}", text)
            guj_numbers = re.findall(r"[૦૧૨૩૪૫૬૭૮૯]{10}", text)
            guj_to_eng_map = str.maketrans("૦૧૨૩૪૫૬૭૮૯", "0123456789")
            guj_numbers = [n.translate(guj_to_eng_map) for n in guj_numbers]
            all_numbers = eng_numbers + guj_numbers

            if not any(n and n[0] in "6789" for n in all_numbers):
                continue

            valid_files.append(f)
        except Exception:
            continue
    return valid_files


def is_property_related(image_path: str) -> bool:
    """
    ✅ Keep image only if it belongs to 'Classified' section:
       - Contains 'Classified' keyword (English/Gujarati)
       OR
       - Contains property keywords AND intent keywords
    """
    try:
        text = pytesseract.image_to_string(Image.open(image_path), lang="eng+guj").lower()

        # 1. If classified heading present → accept immediately
        if any(kw in text for kw in CLASSIFIED_KEYWORDS):
            logger.info("✅ Classified heading found.")
            return True

        # 2. Else, check property-related ads (keywords + intent)
        if any(kw in text for kw in PROPERTY_KEYWORDS):
            logger.info("✅ Property keywords found.")
            return True

    except Exception as e:
        logger.error(f"OCR check failed: {e}")

    return False


# -------------------------------
# Initialize Gemini
# -------------------------------
gemini = GeminiManager(GENAI_KEYS)


# -------------------------------
# Extract Ads
# -------------------------------
def extract_ads_from_columns(image_paths: List[str], meta_info: Dict) -> List[Dict]:
    prompt = """
    Extract only **classified property ads** from this Gujarati newspaper image. Return results **strictly in table format**, no extra text or explanation.

    🎯 GOAL:
    Identify and extract only genuine **property listings for Rent or Sale**, and return them in a structured 11-column format.

    --- 
    ## 🔍 STEP 1: STRICT AD INCLUSION RULES

    ✅ Include ONLY if ALL these conditions are met:
    - Mentions **at least one real estate type**:  
    Flat, Plot, Land, Bungalow, Shop, Commercial, Office, Warehouse, Tenament, Row House, Agricultural Land, Residential Plot

    - Mentions **intent clearly** (sale/rent):  
    - Gujarati: "વેચાય છે", "વેચાણ માટે", "ભાડે છે", "ભાડે આપવું છે", "ભાડે/વેચાણ", "વેચાણ/ભાડે"
    - English: "For Sale", "On Sale", "For Rent", "To Let"

    - Ad is **complete and structured**, not a note, heading, or header box

    - Contains at least one **valid phone number** (after digit conversion)

    ❌ Exclude any ad that:
    - Mentions **need/inquiry only**: "જોઈએ છે", "ભાડે જોઈએ છે", "જમિન જોઈએ છે", "રેક્વાયર", "જગ્યા જોઈએ"
    - Is **legal, notice, or claim**: "જાહેર સૂચના", "Public Notice", "Ownership Claim", "કોર્ટ", "ન્યાયાલય", "લિગલ"
    - Is **non-property**: jobs, PG, hotels, astrology, events, services, hostels, personal, investment projects
    - Is **too vague** (e.g., just says “Plot 200 Var” without rent/sale)
    - Is a **heading or stylized title box**

    --- 
    ## 🔢 STEP 2: GUJARATI TO ENGLISH DIGIT CONVERSION

    Convert Gujarati digits to English:
    ૦→0 | ૧→1 | ૨→2 | ૩→3 | ૪→4 | ૫→5 | ૬→6 | ૭→7 | ૮→8 | ૯→9

    ✅ A valid number must:
    - Be exactly 10 digits
    - Start with 6, 7, 8, or 9
    - Be clearly scannable (not broken, partial, or stylized)

    --- 
    ## 🧠 STEP 3: EXTRACT THE FOLLOWING FIELDS

    - **Type**: Full property type (e.g., “3 BHK Flat”, “Residential Plot”, “Fully Furnished Bungalow”). keep whatever property typ
    - **Value**: Area/size (if mentioned, e.g., 400). Leave blank if not given
    - **UOM**: SqFt, SqYd, Var, Vigha, Acre. Leave blank if not given
    - **Address (English)**: Extract from the ad (e.g., "Satellite, Ahmedabad"). Leave blank if not given
    - **City**: Extract from ad (e.g. Ahmedabad) or default to **Ahmedabad**
    - **Locality**: Extract if available
    - **Contact_Number_1 to 4**: Up to 4 valid mobile numbers
    - **Property_For**: Only "For Sale" or "For Rent" or "For Sale/Rent" (if both mentioned)

    🛑 If any mandatory field is missing or unclear → skip the ad entirely  
    🛑 Do not split one ad into multiple rows unless **clearly separated**
    --- 
    ## 📋 TABLE FORMAT (NO HEADER)

    Output each ad as:

    Type | Value | UOM | Address (English) | City | Locality | Contact_Number_1 | Contact_Number_2 | Contact_Number_3 | Contact_Number_4 | Property_For

    ✅ Example:

    Residential Plot | 400 | SqYd | Near Science City, Ahmedabad | Ahmedabad | Science City | 9825012345 | | | | For Sale

    --- 
    ## ✅ FINAL CHECKLIST FOR EACH AD:

    - [ ] Does it contain both **property type** and **sale/rent intent**?
    - [ ] Is the contact number clearly valid and converted?
    - [ ] Is it not a project, PG, job, or inquiry ad?
    - [ ] Are any misleading formats (headers, labels) avoided?

    --- 
    🛑 RETURN ONLY THE TABLE  
    🛑 IF NO VALID PROPERTY ADS FOUND → return **(empty)**  
    🛑 DO NOT include explanations or interpretations
    """

    extracted = []
    for path in image_paths:
        logger.info(f"🔹 Processing segment: {path}")
        # ❌ Remove this filter
        if not is_property_related(path):
            logger.info(f"⏭️ Skipping non-property segment: {os.path.basename(path)}")
            continue

        try:
            with Image.open(path) as img:
                logger.info(f"🔹 Sending segment to Gemini API...")
                resp = gemini.safe_generate([prompt, img])
                logger.info(resp)

            text = resp.text.strip() if hasattr(resp, "text") else ""
            # Debug: show Gemini output for every segment

            if "(empty)" in text.lower() or "|" not in text:
                continue

            for ln in text.splitlines():
                if ln.strip().startswith("Type |") or all(c in ' -|' for c in ln):
                    continue
                cols = [c.strip() for c in ln.split("|")]
                if len(cols) < 11:
                    logger.warning(f"⚠️ Skipping malformed row (len={len(cols)}): {ln}")
                    continue

                ad_data = {
                    "Type": cols[0] or None, "Value": cols[1] or None, "UOM": cols[2] or None,
                    "Address": cols[3] or None, "City": cols[4] or None, "Locality": cols[5] or None,
                    "Contact_Number_1": cols[6] or None, "Contact_Number_2": cols[7] or None,
                    "Contact_Number_3": cols[8] or None, "Contact_Number_4": cols[9] or None,
                    "Property_For": cols[10] or None, "Author_Name": meta_info["Author_Name"],
                    "Newspaper_Date": meta_info["Newspaper_Date"], "Page_No": meta_info["Page_No"]
                }
                extracted.append(ClassifiedAd(**ad_data).dict())
        except Exception as e:
            logger.error(f"Skipping ad due to error: {e}")
        finally:
            time.sleep(1)
    logger.info(f"🔹 Extraction complete, total ads extracted: {len(extracted)}")
    return extracted


# -------------------------------
# Push Classified Ads
# -------------------------------
def push_to_raw_data(df: pd.DataFrame) -> Tuple[bool, str, int]:
    logger.info(f"🔹 Pushing {len(df)} ads to database...")
    if df.empty: return False, "No data provided to push.", 0
    conn = None
    try:
        conn = pyodbc.connect(DB_CONN_STR)

        cur = conn.cursor()
        sql_insert = """
                     INSERT INTO raw_data (Type, Value, UOM, Address, City, Locality, Contact_Number_1,
                                           Contact_Number_2, Contact_Number_3, Contact_Number_4,
                                           Property_For, Author_Name, Newspaper_Date, Page_No)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                     """
        for _, row in df.iterrows():
            values = tuple(row.get(k) for k in ClassifiedAd.__fields__.keys())
            cur.execute(sql_insert, values)
        conn.commit()
        logger.info(f"✅ Successfully pushed {len(df)} ads to `raw_data`.")
        return True, f"Successfully pushed {len(df)} ads to `raw_data`.", len(df)
    except Exception as e:
        if conn: conn.rollback()
        logger.error(f"❌ Failed to push to `raw_data`: {e}")
        return False, f"Failed to push to `raw_data`: {e}"
    finally:
        if conn: conn.close()
        logger.info("🔹 Database connection closed after push.")


# -------------------------------
# Push Token Metadata
# -------------------------------
def push_token_metadata(meta: Dict, no_of_records: int = 0, page_no: Optional[int] = None) -> Tuple[bool, str]:
    conn = None
    try:
        conn = pyodbc.connect(DB_CONN_STR)

        cur = conn.cursor()

        # Always INSERT a new row
        cur.execute("""
                    INSERT INTO newspaper_meta_data
                    (newspaper_date, author_name, no_of_records, page_no, total_requests, total_tokens, newspaper_link,
                     api_key_used, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, GETDATE())
                    """, (
                        meta.get("newspaper_date"),
                        meta.get("author_name"),
                        no_of_records,
                        page_no,
                        meta.get("requests"),
                        meta.get("tokens"),
                        meta.get("newspaper_link"),  # make sure meta contains this
                        ",".join(meta.get("api_key_used", [])) if isinstance(meta.get("api_key_used"),
                                                                             list) else meta.get(
                            "api_key_used")
                    ))

        conn.commit()
        logger.info("✅ Metadata saved successfully.")
        return True, (
            f"✅ Metadata inserted → Requests={meta.get('requests')}, Tokens={meta.get('tokens')}, "
            f"Records={no_of_records}, Date={meta.get('newspaper_date')}, "
            f"Author={meta.get('author_name')}, Link={meta.get('newspaper_link')}",
            f"API Keys={meta.get('api_keys_used')}"
        )
    except Exception as e:
        if conn:
            conn.rollback()
            logger.error(f"❌ Failed to push metadata: {e}")
        return False, f"❌ Failed to insert metadata: {e}"
    finally:
        if conn:
            conn.close()
            logger.info("🔹 Database connection closed after metadata push.")


# -------------------------------
# Full Pipeline
# -------------------------------

# logger = logging.getLogger(__name__)

def process_and_push_scraped_image(
        scraped_image_path: str,
        author_name: str,
        newspaper_date: date,
        page_num: int,
        newspaper_link: str = ""
) -> Tuple[Optional[pd.DataFrame], str]:
    logger.info(f"DEBUG → newspaper_link = '{newspaper_link}'")
    logger.info(f"DEBUG → scraped_image_path = '{scraped_image_path}'")

    original_link_or_url = scraped_image_path

    # If it's a URL, download the image temporarily
    if scraped_image_path.startswith("http://") or scraped_image_path.startswith("https://"):
        try:
            response = requests.get(scraped_image_path, stream=True)
            response.raise_for_status()
            with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp_file:
                tmp_file.write(response.content)
                scraped_image_path = tmp_file.name
            logger.info(f"Downloaded image from URL: {scraped_image_path}")
        except Exception as e:
            logger.error(f"Failed to download image from URL: {e}")
            return None, f"Error downloading image from URL: {e}"
    else:
        scraped_image_path = scraped_image_path

    if not os.path.exists(scraped_image_path):
        return None, "Error: Scraped image path does not exist."

    # Segment image
    segmented_paths = segment_image(scraped_image_path, author_name)
    if not segmented_paths:
        return None, "Image segmentation failed or produced no columns."

    # Meta info for ads extraction
    meta_info = {
        "Author_Name": author_name,
        "Newspaper_Date": newspaper_date.strftime("%Y-%m-%d"),
        "Page_No": page_num
    }
    extracted_ads_list = extract_ads_from_columns(segmented_paths, meta_info)

    for path in segmented_paths:
        # if os.path.exists(path): os.remove(path)
        if isinstance(path, tuple):  # Sandesh returns (file, numbers)
            fpath = path[0]
        else:  # others return plain file path
            fpath = path

        if os.path.exists(fpath):
            os.remove(fpath)

    def deduplicate_ads(ads_df: pd.DataFrame) -> pd.DataFrame:
        """
        Remove duplicates where (Type, Value, UOM, Contact_Number_1) are the same.
        Keeps the first occurrence.
        """
        # Convert columns to strings and lowercase to avoid NaN/None issues
        cols = ["Type", "Value", "UOM", "Contact_Number_1"]
        if ads_df.empty:
            return ads_df
        for c in cols:
            ads_df[c] = ads_df[c].astype(str).str.strip().str.lower()

        deduped_df = ads_df.drop_duplicates(subset=cols, keep="first")
        # logger.info(f"✅ Deduplicated ads: {len(deduped_df)} (removed {len(ads_df) - len(deduped_df)})")

        try:
            logger.info(f"✅ Deduplicated ads: {len(deduped_df)} (removed {len(ads_df) - len(deduped_df)})")
        except BrokenPipeError:
            logger.warning("Client disconnected before logging deduplication result.")

        return deduped_df

    # --- Convert to DataFrame and deduplicate ---
    ads_df = pd.DataFrame(extracted_ads_list or [])
    ads_df = deduplicate_ads(ads_df)

    no_of_records = len(ads_df)
    logger.info(f"✅ Number of records after deduplication: {no_of_records}")

    summary = gemini.token_logger.get_summary()
    # Ensure 'no_of_records' is NOT inside summary to avoid duplication
    if "no_of_records" in summary:
        logger.info("⚠️ Removing 'no_of_records' from summary to avoid duplication")
        summary.pop("no_of_records")

    success, push_message, actual_no_of_records = push_to_raw_data(ads_df)

    # Then use `actual_no_of_records` when pushing metadata
    summary = gemini.token_logger.get_summary()
    summary.pop("no_of_records", None)
    summary["newspaper_date"] = newspaper_date.strftime("%Y-%m-%d")
    summary["author_name"] = author_name
    summary["newspaper_link"] = newspaper_link if newspaper_link else scraped_image_path
    summary["api_key_used"] = [GENAI_KEYS[gemini.index]]

    logger.info(f"🔹 Pushing token metadata with actual pushed records: {actual_no_of_records}")
    push_token_metadata(summary, actual_no_of_records, page_num)

    gemini.token_logger.reset()
    # push_token_metadata(summary)
    logger.info(f"🔹 Push to database result: {push_message}")

    return ads_df, push_message
