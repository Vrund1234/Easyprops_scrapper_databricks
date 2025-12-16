import streamlit as st
import pandas as pd
import os
import tempfile
from typing import Optional
from datetime import date, datetime
import re
import subprocess
import sys

# Required modules
import ad_extractor
import transformation_script

# PAGE & SESSION CONFIGURATION
if "logged_in" not in st.session_state or not st.session_state.logged_in:
    st.set_page_config(page_title="Login - EasyProps", layout="centered",
                       page_icon="https://www.easyprops.com/favicon.ico")
else:
    st.set_page_config(page_title="EasyProps Ads Extractor", layout="wide",
                       page_icon="https://www.easyprops.com/favicon.ico")

# SESSION STATE INITIALIZATION
if "logged_in" not in st.session_state: st.session_state.logged_in = False

# LOGIN PAGE
if not st.session_state.logged_in:

    # Hide sidebar on login
    st.markdown("""
        <style>
            [data-testid="stSidebar"] { display: none; }
        </style>
        """, unsafe_allow_html=True)
    
    st.image("http://103.240.34.122:8088/images/logo.svg", width=350)
    st.title("🔐 Login to EasyProps Extractor")
    with st.form("login_form"):
        username, password = st.text_input("Username"), st.text_input("Password", type="password")
        if st.form_submit_button("Log In"):
            if username == "admin" and password == "admin":
                st.session_state.logged_in = True
                st.rerun()
            else:
                st.error("Invalid credentials")
    st.stop()

# AFTER LOGIN
import analysis_module as Analysis

# st.sidebar.title("Navigation")

page = st.sidebar.radio("Go to", ["Scrapper", "Analysis"])

if page == "Analysis":
    Analysis.render_dashboard()
    st.stop()


# HELPER FUNCTIONS
def create_new_source(source_id: int) -> dict:
    return {'id': source_id, 'url': "", 'author': "Gujarat Samachar", 'date': date.today(),
            'page_number': 1, 'image_to_process': None, 'preview_image': None, 'error_message': None}


def add_source_row():
    new_id = max(s['id'] for s in st.session_state.sources) + 1 if st.session_state.sources else 0
    st.session_state.sources.append(create_new_source(new_id))
    st.session_state.ads_df = None
    st.session_state.transform_message = None


def remove_source_row(source_id_to_remove: int):
    if len(st.session_state.sources) > 1:
        st.session_state.sources = [s for s in st.session_state.sources if s['id'] != source_id_to_remove]
    else:
        st.toast("Cannot remove the last source row.", icon="⚠️")


def extract_all_from_url(url: str) -> tuple[str, Optional[date], int]:
    author, dt, page = "Gujarat Samachar", date.today(), 1
    if "sandesh.com" in url:
        author = "Sandesh"
    elif "divyabhaskar.co.in" in url:
        author = "Divya Bhaskar"
    elif "gujaratsamachar.com" in url:
        author = "Gujarat Samachar"
    elif "navgujaratsamay.com" in url:
        author = "Nav Gujarat Samay"
    elif "indiatimes.com" in url:
        author = "Times of India"
    date_match = re.search(r'date=(\d{4}-\d{2}-\d{2})', url) or re.search(r'/(\d{4}-\d{2}-\d{2})', url) or re.search(
        r'/(\d{2}-\d{2}-\d{4})', url)
    if date_match:
        date_str = date_match.group(1)
        for fmt in ('%Y-%m-%d', '%d-%m-%Y'):
            try:
                dt = datetime.strptime(date_str, fmt).date();
                break
            except ValueError:
                pass
    page_match = re.search(r'[#/]page/(\d+)', url, re.IGNORECASE) or re.search(r'pid=(\d+)', url) or re.search(
        r'/(\d+)$', url.split('?')[0].strip('/'))
    if page_match:
        try:
            page = int(page_match.group(1))
        except (ValueError, IndexError):
            pass
    return author, dt, page


# SESSION STATE INITIALIZATION
if 'sources' not in st.session_state: st.session_state.sources = [create_new_source(0)]
if 'ads_df' not in st.session_state: st.session_state.ads_df = None
if 'transform_message' not in st.session_state: st.session_state.transform_message = None
if 'view_image_details' not in st.session_state: st.session_state.view_image_details = None

cols = st.columns(4)
if st.session_state.view_image_details:
    st.header(st.session_state.view_image_details["title"])
    st.image(st.session_state.view_image_details["path"], use_container_width=True)
    with cols[0]:
        if st.button("⬅️ Back"):
            st.session_state.view_image_details = None
            st.rerun()
else:
    st.title("📰 EasyProps - Ad Extraction & Transformation")
    top_row = st.columns([1, 0.2])
    with top_row[0]:
        st.subheader("Help Guides")
        help_cols = st.columns(5)
        with help_cols[0]:
            with st.popover("Gujarat Samachar", width="stretch"):
                st.markdown("""
                1.  Get your URL form [Gujarat Samachar](https://epaper.gujaratsamachar.com/ahmedabad) website.
                2.  Paste that URL into E-paper URL box.
                2.  **News Paper Date & Page** will be fetched form the URL box.
                3.  Click **Scrape & Preview**.
                """)
        with help_cols[1]:
            with st.popover("Nav Gujarat Samay", width="stretch"):
                st.markdown("""
                1.  Go to the [Nav Gujarat Samay E-paper](https://epaper.navgujaratsamay.com/) website.
                2.  Navigate to the **exact date and page** you want to scrape.
                3.  **Copy the complete URL** from your browser's address bar.
                4.  Paste it in the 'E-paper URL' box. All details will be auto-detected.
                """)
        with help_cols[2]:
            with st.popover("Times of India", width="stretch"):
                st.markdown("""
                1.  Go to the [Times of India E-paper](https://epaper.indiatimes.com/) website.
                2.  **Copy the main URL** (e.g., *https://epaper.indiatimes.com/timesepaper/...*). The date in this URL doesn't matter.
                3.  Paste the URL into the 'E-paper URL' box.
                4.  **Manually set the correct Date and Page number** using the widgets. The scraper needs these to navigate.
                5.  Click **Scrape & Preview**. The script will log in and find your selection automatically.
                """)
        with help_cols[3]:
            with st.popover("Divya Bhaskar", width="stretch"):
                st.markdown("""
                1.  Go to the [Divya Bhaskar E-paper](https://www.divyabhaskar.co.in/epaper/) website.
                2.  Navigate to the **exact date and page** you want to scrape.
                3.  **Copy the complete URL** from your browser's address bar.
                4.  Paste it in the 'E-paper URL' box.
                5.  **First-Time Use:** A browser window will open for a **one-time manual login**. After logging in, the script will proceed. This will not be required again.\n
                **Login Credentials:**\n
                            Phone No: +91 
                """)
        with help_cols[4]:
            with st.popover("Sandesh", width="stretch"):
                st.markdown("""
                1.  Go to the [Sandesh E-paper](https://sandesh.com/epaper/ahmedabad) website.
                2.  Navigate to the **exact date and page** you want to scrape.
                3.  **Copy the complete URL** from your browser's address bar.
                4.  Paste it in the 'E-paper URL' box. Author Name & Date will be auto-detected.
                5.  You are required to select **Page Number** manually.
                """)

    with top_row[1]:
        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown(" ");
        st.markdown(" ")
        st.button("➕ Add More Source Rows", on_click=add_source_row, width="stretch")

    st.header("Provide Newspaper Sources")
    st.write("Enter a URL to automatically detect Author, Date, and Page, or upload an image directly.")

    for i, source in enumerate(st.session_state.sources[:]):
        st.markdown("---" if i > 0 else "")
        cols = st.columns([4, 2, 2, 1, 1.4, 0.4])

        with cols[0]:  # URL and File Uploader
            new_url = st.text_input("E-paper URL", value=source['url'], key=f"url_{source['id']}",
                                    placeholder="Enter newspaper URL...")
            if new_url != source['url']:
                source['url'] = new_url
                source['author'], source['date'], source['page_number'] = extract_all_from_url(new_url)
                st.rerun()
            uploaded_file = st.file_uploader("Or Upload Image", type=["jpg", "jpeg", "png"],
                                             key=f"upload_{source['id']}", label_visibility="collapsed")
            if uploaded_file:
                with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
                    tmp.write(uploaded_file.getvalue());
                    source['image_to_process'] = source['preview_image'] = tmp.name
                source['url'] = ""

        with cols[1]:  # Author
            author_options = ["Gujarat Samachar", "Nav Gujarat Samay", "Times of India", "Divya Bhaskar", "Sandesh"]
            try:
                author_index = author_options.index(source['author'])
            except ValueError:
                author_index = 0
            source['author'] = st.selectbox("Author", author_options, key=f"author_{source['id']}", index=author_index)

        with cols[2]:  # Date
            source['date'] = st.date_input("Date", value=source['date'], key=f"date_{source['id']}")
        with cols[3]:  # Page
            source['page_number'] = st.number_input("Page", min_value=0, value=source['page_number'],
                                                    key=f"page_{source['id']}")
            page_is_valid = source['page_number'] <= 30
            if not page_is_valid:
                st.error("Enter valid number (Max 30).")

        with cols[4]:  # Scrape Button
            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("Scrape & Preview", key=f"scrape_{source['id']}",
                         disabled=(not source['url'] or not page_is_valid)):
                source['error_message'] = None;
                source['image_to_process'] = None;
                source['preview_image'] = None
                with st.spinner(f"This May Take A Moment..."):
                    author_map = {"Sandesh": "Scripts/sandesh_script.py",
                                  "Divya Bhaskar": "Scripts/divya_bhaskar_extractor.py",
                                  "Gujarat Samachar": "Scripts/gujaratsamachar_script.py",
                                  "Nav Gujarat Samay": "Scripts/nav_gujarat_script.py",
                                  "Times of India": "Scripts/toi_script.py"}
                    script_to_run = author_map.get(source['author'])
                    url_to_scrape = source['url']
                    if source['author'] == "Gujarat Samachar": date_str = source['date'].strftime(
                        '%d-%m-%Y'); url_to_scrape = f"https://epaper.gujaratsamachar.com/ahmedabad/{date_str}/{source['page_number']}"
                    # command = [sys.executable, script_to_run, "--url", url_to_scrape]
                    command = [sys.executable, "-u", script_to_run, "--url", url_to_scrape]
                    if source['author'] in ["Times of India", "Sandesh", "Nav Gujarat Samay",
                                            "Gujarat Samachar"]: command.extend(["--page", str(source['page_number'])])
                    if source['author'] == "Times of India": command.extend(
                        ["--date", source['date'].strftime('%Y-%m-%d')])
                    try:
                        proc = subprocess.Popen(
                            command,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,   # ✅ capture stderr
                            text=True,
                            bufsize=1
                        )

                        img_path = None
                        stderr_lines = []

                        # Read stdout line-by-line
                        for line in proc.stdout:
                            line = line.strip()
                            if not line:
                                continue

                            # Debug print
                            print(line)

                            if line.startswith("RESULT:"):
                                img_path = line.replace("RESULT:", "").strip()

                            elif line.lower().endswith((".png", ".jpg", ".jpeg")):
                                img_path = line

                        # Read stderr AFTER process ends
                        stderr_output = proc.stderr.read().strip()
                        proc.wait()

                        # ---- DECISION LOGIC ----
                        if proc.returncode != 0:
                            if stderr_output:
                                source['error_message'] = f"Scraper failed:\n{stderr_output}"
                            else:
                                source['error_message'] = "Scraper failed with no error output."
                        elif img_path and os.path.exists(img_path):
                            source['image_to_process'] = source['preview_image'] = img_path
                        else:
                            source['error_message'] = "Scraper finished but did not return a valid image."



                    except Exception as e:
                        source['error_message'] = f"Unexpected error: {e}"


                    except subprocess.CalledProcessError as e:
                        # This specifically catches errors where the script fails (non-zero exit code)
                        error_details = f"The scraper script failed with an error.\n\n--- STDERR ---\n{e.stderr}"
                        print(error_details, file=sys.stderr)
                        source['error_message'] = error_details

                    except Exception as e:
                        # This is a general catch-all for other errors like timeouts
                        error_details = f"An unexpected error occurred: {e}"
                        print(error_details, file=sys.stderr)
                        source['error_message'] = error_details
                    # --- END OF MODIFIED BLOCK ---

        with cols[5]:  # Remove Button
            st.markdown("<br>", unsafe_allow_html=True);
            st.button("❌", key=f"remove_{source['id']}", on_click=remove_source_row, args=(source['id'],))

        if source.get('preview_image'):
            preview_cols = st.columns([0.065, 0.7])
            with preview_cols[0]:
                st.image(source['preview_image'], caption="Image Preview", width=150)
            with preview_cols[1]:
                st.markdown("<br><br>", unsafe_allow_html=True)
                if st.button("👁️", key=f"view_full_{source['id']}"):
                    with cols[1]:
                        st.session_state.view_image_details = {
                            "path": source['image_to_process'],
                            "title": f"Full Preview: {source['author']} - {source['date']}"
                        }
                    st.rerun()

    st.markdown("---")
    st.header("Extract & Transform Data")

    action_cols = st.columns(3)
    sources_ready = any(s.get('image_to_process') for s in st.session_state.sources)

    with action_cols[0]:
        if st.button("🔍 Extract & Push Raw Data", width="stretch", disabled=not sources_ready):
            st.session_state.ads_df = None
            st.session_state.transform_message = None
            all_ads_df = []
            with st.spinner("Processing all sources..."):
                for source in st.session_state.sources:
                    if source.get('image_to_process'):
                        st.write(f"Processing source for {source['author']} on {source['date']}...")
                        df, push_message = ad_extractor.process_and_push_scraped_image(
                            scraped_image_path=source['image_to_process'],
                            author_name=source['author'],
                            newspaper_date=source['date'],
                            page_num=source['page_number'],
                            newspaper_link=source['url']
                        )
                        source['preview_image'] = None
                        source['image_to_process'] = None
                        if "Successfully" in push_message:
                            st.success(push_message)
                        else:
                            st.warning(push_message)
                        if df is not None and not df.empty:
                            all_ads_df.append(df)
            st.session_state.ads_df = pd.concat(all_ads_df, ignore_index=True) if all_ads_df else pd.DataFrame()

    with action_cols[1]:
        st.download_button("⬇️ Download Raw CSV", st.session_state.ads_df.to_csv(index=False).encode(
            'utf-8') if st.session_state.ads_df is not None else "", "raw_ads_data.csv", width="stretch",
                           disabled=(st.session_state.ads_df is None or st.session_state.ads_df.empty))
    with action_cols[2]:
        if st.button("🚀 Transform Data", width="stretch",
                     disabled=(st.session_state.ads_df is None or st.session_state.ads_df.empty)):
            with st.spinner("Transforming data..."):
                try:
                    transformed_df = transformation_script.transform_data(st.session_state.ads_df)
                    status_message = transformation_script.push_transformed_data(transformed_df)
                    st.session_state.transform_message = status_message
                except Exception as e:
                    st.session_state.transform_message = f"An error occurred during transformation: {e}"

    if st.session_state.ads_df is not None:
        st.markdown("### Review Extracted Raw Data")
        st.data_editor(st.session_state.ads_df, num_rows="dynamic", use_container_width=True)

    if st.session_state.transform_message:
        if "error" in str(st.session_state.transform_message).lower():
            st.error(st.session_state.transform_message)
        else:
            st.success(st.session_state.transform_message)