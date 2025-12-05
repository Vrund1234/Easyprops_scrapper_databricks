import pandas as pd
import pyodbc
import re
import sys
import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# from config import conn_str

db_server = os.getenv("DB_SERVER")
db_name = os.getenv("DB_NAME")
db_user = os.getenv("DB_USER")
db_password = os.getenv("DB_PASSWORD")
db_encrypt = os.getenv("DB_ENCRYPT", "No")  # Default to "No" if not set
db_trust_cert = os.getenv("DB_TRUST_CERT", "yes")  # Default to "yes" if not set

conn_str = (
    f"DRIVER={{ODBC Driver 18 for SQL Server}};"
    f"SERVER={db_server},1433;"
    f"DATABASE={db_name};"
    f"UID={db_user};"
    f"PWD={db_password};"
    f"Encrypt={db_encrypt};"
    f"TrustServerCertificate={db_trust_cert};"
)


def get_connection():
    try:
        return pyodbc.connect(conn_str)
    except Exception as e:
        print(f"Database connection failed: {e}", file=sys.stderr)
        raise


def ensure_is_duplicate_column(cursor):
    cursor.execute("""
        IF COL_LENGTH('transformed_data', 'is_duplicate') IS NULL
        BEGIN
            ALTER TABLE transformed_data ADD is_duplicate NVARCHAR(10) DEFAULT '0'
        END
    """)


# Helper Functions
def convert_to_sqfeet(row):
    value_obj, uom_obj = row['Value'], row['UOM']
    if pd.isnull(value_obj) or pd.isnull(uom_obj): return None
    value_str, uom_str_clean = str(value_obj).strip(), str(uom_obj).strip().lower().replace('.', '').replace(',',
                                                                                                             '').replace(
        ' ', '')
    if not value_str or not uom_str_clean: return None
    try:
        if '-' in value_str:
            parts = value_str.replace(' ', '').split('-')
            numbers = [float(p) for p in parts if p.replace('.', '', 1).isdigit()]
            value_num = sum(numbers) / 2 if len(numbers) == 2 else None
        else:
            value_num = float(value_str)
    except (ValueError, TypeError):
        return None
    if value_num is None: return None
    uom_mapping = {'carpet_sqft': 1.0, 'sqyd': 9.0, 'var': 9.0, 'sqm': 10.7639, 'acre': 43560, 'hectare': 107639,
                   'cent': 435.6, 'marla': 272.25, 'guntha': 1089,
                   'bigha': 17424, 'vigha': 17424, 'katha': 1361, 'grounds': 2400, 'perch': 272.25, 'kanals': 5445}
    factor = uom_mapping.get(uom_str_clean)
    return round(value_num * factor, 2) if factor else None


uom_alias_mapping = {
    'carpet_sqft': ['sq ft', 'sqft', 'sqfeet', 'squarefeet', 'sq. ft', 'sq. feet', 'ft', 'Ft', 'sqft.', 'feet', 'SqFt',
                    'carpetsqft', 'carpet sqft', 'carpetft'],
    'sqyd': ['sq yd', 'sqyd', 'sqy', 'sqyard', 'sqyards', 'yards', 'yard', 'sq yard', 'sqyd.', 'SqYd', 'Sq. Yards'],
    'var': ['vaar', 'var', 'sqvar', 'vaar carpet', 'var carpet', 'varcarpet', 'sq var', 'sq. var', 'Var', 'Vaar'],
    'sqm': ['sqm', 'sqmt', 'sqmtr', 'sqmtrs', 'sqmeter', 'sqmeters', 'Sq.Mtr', 'Sq Mtr', 'SqMtr'],
    'hectare-are-sqmtr': ['Hectare-Are-Sq.Mtr'], 'acre': ['acre', 'acres'], 'hectare': ['hectare', 'hectares'],
    'cent': ['cent', 'cents'],
    'marla': ['marla'], 'guntha': ['guntha'], 'bigha': ['bigha'], 'vigha': ['vigha'], 'katha': ['katha'],
    'grounds': ['grounds'], 'perch': ['perch'], 'kanals': ['kanals']}


def normalize_uom(uom):
    if not uom or pd.isnull(uom): return None
    uom_clean = uom.lower().strip().replace('.', '').replace(',', '').replace(' ', '')
    for standard, aliases in uom_alias_mapping.items():
        for alias in aliases:
            if uom_clean == alias.lower().strip().replace('.', '').replace(',', '').replace(' ', ''): return standard
    return uom_clean


def extract_bhk(type_str):
    if pd.isnull(type_str): return None
    text = type_str.lower().strip()
    if not re.search(r'\b(bhk|bedroom|bed)\b', text): return None
    text = text.replace('/', ' ').replace('&', ' ')
    digit_matches = re.findall(r'\b\d+\b', text)
    if not digit_matches: return None
    return ','.join(str(num) for num in sorted(set(int(num) for num in digit_matches)))


def extract_furnished_type(type_str):
    if pd.isnull(type_str): return ""
    text = type_str.lower()

    text = text.replace("-", " ")
    if "fully furnished" in text:
        return "Fully Furnished"
    elif "semi furnished" in text:
        return "Semi Furnished"
    elif "furnished" in text:
        return "Furnished"
    else:
        return ""


def generate_sequential_ids(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df

    df_clean = df.copy()

    newspaper_code_map = {
        "Gujarat Samachar": "GUSM",
        "Sandesh": "SNDE",
        "Divya Bhaskar": "DVBH",
        "Navgujarat Samay": "NVGJ",
        "Times Of India": "TOIN"
    }
    code_last_seq = {}
    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM transformed_data")
            for row in cursor.fetchall():
                id_val = row[0]
                match = re.match(r"\d{8}/([A-Z]+)/(\d+)", id_val)
                if match:
                    code, seq = match.groups()
                    seq_num = int(seq)
                    code_last_seq[code] = max(code_last_seq.get(code, 0), seq_num)
    except Exception as e:
        raise Exception(f"Failed to fetch existing IDs: {e}")

    new_ids = []

    for _, row in df_clean.iterrows():
        author = row.get('Author_Name')
        newspaper_date = row.get('Newspaper_Date')

        if pd.isnull(author) or pd.isnull(newspaper_date):
            new_ids.append("INVALID_ID")
            continue

        code = newspaper_code_map.get(str(author).strip().title(), "UNKW")

        try:
            date_str = pd.to_datetime(newspaper_date).strftime('%Y%m%d')
        except Exception:
            new_ids.append("INVALID_ID")
            continue

        next_seq = code_last_seq.get(code, 0) + 1
        new_id = f"{date_str}/{code}/{str(next_seq).zfill(4)}"
        new_ids.append(new_id)
        code_last_seq[code] = next_seq

    df_clean['id'] = new_ids
    print("Sequential IDs generated successfully (based only on author/newspaper).")
    return df_clean


def update_newspaper_meta_data(df: pd.DataFrame):
    if df.empty:
        print("No new data to update in newspaper_meta_data.")
        return
    try:
        with get_connection() as conn:
            cursor = conn.cursor()

            id_list = df['id'].tolist()
            placeholders = ','.join('?' for _ in id_list)
            sql_fetch_dup = f"SELECT id, is_duplicate FROM transformed_data WHERE id IN ({placeholders})"
            id_isdup_map = {row.id: row.is_duplicate for row in cursor.execute(sql_fetch_dup, id_list).fetchall()}
            df['is_duplicate'] = df['id'].map(id_isdup_map)

            new_non_duplicate_df = df[df['is_duplicate'] == 0]
            if new_non_duplicate_df.empty:
                print("No non-duplicate rows to update in newspaper_meta_data.")
                return

            grouped = new_non_duplicate_df.groupby(['Newspaper_Date', 'Author_Name'])

            for (date, author), group_df in grouped:
                record_count = len(group_df)

                group_df = group_df.rename(columns={'Page_No': 'page_no'})
                page_numbers = group_df['page_no'].dropna().astype(str).str.strip().unique()
                page_numbers_str = ','.join(sorted(set(page_numbers))) if len(page_numbers) > 0 else None

                exists = cursor.execute(
                    "SELECT 1 FROM newspaper_meta_data WHERE [newspaper_date] = ? AND author_name = ?",
                    (date, author)).fetchone()

                if exists:
                    cursor.execute("""
                                   UPDATE newspaper_meta_data
                                   SET
                                       [page_no] = ?
                                   WHERE [newspaper_date] = ? AND author_name = ?
                                   """, (page_numbers_str, date, author))
                else:
                    cursor.execute("""
                                   INSERT INTO newspaper_meta_data ([newspaper_date], author_name, no_of_records, [page_no])
                                   VALUES (?, ?, ?, ?)
                                   """, (date, author, record_count, page_numbers_str))

            conn.commit()
            print(f"🧾 newspaper_meta_data updated with {len(grouped)} new record(s), including page numbers.")
    except Exception as e:
        raise Exception(f"Error updating newspaper_meta_data: {e}")

    # Cleans, transforms, and assigns IDs to the raw data


def transform_data(df_raw: pd.DataFrame) -> pd.DataFrame:
    if df_raw.empty: return df_raw
    df = df_raw.copy()
    
    # 🚀 FIX: remove img_path so it does NOT go to transformed_data
    if 'img_path' in df.columns:
        df = df.drop(columns=['img_path'])

        
    placeholder_values = {"", "---", "--", "n/a", "na", "null", "none"}
    check_cols = [col for col in df.columns if col not in {'Author_Name', 'Newspaper_Date'}]
    df_clean = df[~df.apply(lambda row: all(str(row[col]).strip().lower() in placeholder_values for col in check_cols),
                            axis=1)].copy()
    if df_clean.empty:
        print("All new rows were empty and have been dropped.");
        return df_clean
    print("Applying transformations...")
    df_clean['UOM'] = df_clean['UOM'].apply(normalize_uom)
    df_clean['SqFeet'] = df_clean.apply(convert_to_sqfeet, axis=1)
    df_clean['BHK'] = df_clean['Type'].apply(extract_bhk)
    df_clean['Furnished_type'] = df_clean['Type'].apply(extract_furnished_type)
    print("Transformations applied successfully.")
    df_with_ids = generate_sequential_ids(df_clean)
    return df_with_ids


# Pushes transformed data to the database
def push_transformed_data(df_transformed: pd.DataFrame) -> str:
    if df_transformed.empty:
        return "✅ No new data was available to push to the transformed table."
    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            ensure_is_duplicate_column(cursor)
            insert_cols = [col for col in df_transformed.columns if col != 'is_duplicate']
            columns_str, placeholders = ','.join(f"[{col}]" for col in insert_cols), ','.join('?' for _ in insert_cols)
            sql_insert = f"INSERT INTO transformed_data ({columns_str}) VALUES ({placeholders})"
            for _, row in df_transformed.iterrows():
                cursor.execute(sql_insert, tuple(row.where(pd.notnull(row), None)[col] for col in insert_cols))
            conn.commit()
            print(f"Successfully inserted {len(df_transformed)} rows.")
            print("Marking duplicates...")
            sql_dedupe = """
                         WITH RankedRows AS (SELECT id,
                                                    created_at,
                                                    ROW_NUMBER() OVER (
                        PARTITION BY Type, Value, UOM, SqFeet, Address, Contact_Number_1, Contact_Number_2, Contact_Number_3, Contact_Number_4, Property_For, Newspaper_Date
                        ORDER BY created_at
                    ) AS row_num
                                             FROM transformed_data)
                         UPDATE t
                         SET is_duplicate = CASE WHEN r.row_num = 1 THEN '0' ELSE '1' END FROM transformed_data t JOIN RankedRows r
                         ON t.id = r.id; \
                         """
            cursor.execute(sql_dedupe)
            conn.commit()
            print("Duplicate marking complete.")

            update_newspaper_meta_data(df_transformed)

        return f"Transformation successful. {len(df_transformed)} new rows processed and pushed."
    except Exception as e:
        raise Exception(f"An unexpected error occurred during the database push: {e}")
