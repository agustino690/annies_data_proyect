import os
import glob
from datetime import datetime, timezone

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect

# ============================================================
# CONFIG
# ============================================================
load_dotenv()

SQL_CONN_STR = os.getenv("SQL_CONN_STR")
DATA_DIR = os.getenv("DATA_DIR", "./data")
MAX_TOTAL_ROWS = 3_000_000  # <-- global cap

if not SQL_CONN_STR:
    raise ValueError("Missing SQL_CONN_STR in .env")

engine = create_engine(SQL_CONN_STR, fast_executemany=True)

# ============================================================
# FILE -> TABLE MAPPING
# ============================================================
FILE_TABLE_MAP = {
    "sales": "stg_sales",
    "purchases": "stg_purchases",
    "invoicepurchases": "stg_vendor_invoices",
    "purchaseprices": "stg_purchase_prices",
    "2017purchasepricesdec": "stg_purchase_prices",
    "beginv": "stg_beginning_inventory",
    "endinv": "stg_ending_inventory",
}

# ============================================================
# COLUMN ALIASES (CSV -> SQL canonical)
# ============================================================
ALIASES = {
    # IDs / dimensions
    "inventoryid": "inventory_id",
    "store": "store",
    "brand": "brand",
    "description": "description",
    "size": "size",
    "volume": "volume",
    "classification": "classification",

    # sales
    "salesquantity": "sales_quantity",
    "salesdollars": "sales_dollars",
    "salesprice": "sales_price",
    "salesdate": "sale_date",
    "excisetax": "excise_tax",

    # vendor
    "vendorno": "vendor_no",
    "vendornumber": "vendor_no",
    "vendorname": "vendor_name",

    # purchases / invoices
    "purchasedate": "purchase_date",
    "invoicedate": "invoice_date",
    "invoiceno": "invoice_no",
    "purchaseprice": "purchase_price",
    "price": "fallback_price",

    # inventory
    "onhand": "on_hand_qty",
    "onhanddollars": "on_hand_dollars",
}

NUMERIC_COLS = {
    "store", "brand", "volume", "classification",
    "sales_quantity", "sales_dollars", "sales_price", "excise_tax",
    "vendor_no", "purchase_price", "fallback_price",
    "on_hand_qty", "on_hand_dollars", "quantity", "dollars"
}

DATE_COLS = {"sale_date", "purchase_date", "invoice_date", "inventory_date"}


# ============================================================
# HELPERS
# ============================================================
def norm_name(s: str) -> str:
    return str(s).strip().lower().replace(" ", "").replace("_", "").replace("-", "")


def detect_target_table(file_path: str) -> str:
    fname = norm_name(os.path.basename(file_path))
    for k, v in FILE_TABLE_MAP.items():
        if norm_name(k) in fname:
            return v
    raise ValueError(f"Could not map file to staging table: {os.path.basename(file_path)}")


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    # normalize raw columns
    base_cols = [norm_name(c) for c in df.columns]
    df.columns = base_cols

    # apply aliases
    df = df.rename(columns={c: ALIASES.get(c, c) for c in df.columns})

    # remove duplicated columns after renaming
    df = df.loc[:, ~df.columns.duplicated()]
    return df


def get_db_columns(table_name: str, schema: str = "dbo") -> list[str]:
    insp = inspect(engine)
    cols = insp.get_columns(table_name, schema=schema)
    return [c["name"].lower() for c in cols]


def cast_types(df: pd.DataFrame) -> pd.DataFrame:
    for c in df.columns:
        if c in NUMERIC_COLS:
            df[c] = pd.to_numeric(df[c], errors="coerce")
        elif c in DATE_COLS:
            # Handles values like "2016-01-01"
            df[c] = pd.to_datetime(df[c], errors="coerce").dt.date
    return df


def enrich_technical_columns(df: pd.DataFrame, file_name: str) -> pd.DataFrame:
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)

    if "load_ts" in df.columns:
        df["load_ts"] = pd.to_datetime(df["load_ts"], errors="coerce")
        df["load_ts"] = df["load_ts"].fillna(pd.Timestamp(now_utc))

    if "source_file" in df.columns:
        df["source_file"] = df["source_file"].fillna(file_name)

    return df


def align_to_destination(df: pd.DataFrame, table_name: str) -> pd.DataFrame:
    db_cols = get_db_columns(table_name, "dbo")

    # create missing destination columns as None
    for c in db_cols:
        if c not in df.columns:
            df[c] = None

    # keep only destination columns in destination order
    return df[db_cols]


def truncate_staging():
    tables = [
        "stg_sales",
        "stg_purchases",
        "stg_vendor_invoices",
        "stg_purchase_prices",
        "stg_beginning_inventory",
        "stg_ending_inventory",
    ]
    with engine.begin() as conn:
        for t in tables:
            conn.exec_driver_sql(
                f"IF OBJECT_ID('dbo.{t}','U') IS NOT NULL TRUNCATE TABLE dbo.{t};"
            )
    print("[INFO] Staging tables truncated.")


def load_csv(file_path: str, remaining_quota: int) -> int:
    """
    Loads up to remaining_quota rows from one CSV.
    Returns number of rows inserted.
    """
    if remaining_quota <= 0:
        print(f"[INFO] Quota reached. Skipping file: {os.path.basename(file_path)}")
        return 0

    file_name = os.path.basename(file_path)
    target_table = detect_target_table(file_path)

    print(f"\n[INFO] Processing: {file_name}")
    print(f"[INFO] Target table: dbo.{target_table}")
    print(f"[INFO] Remaining quota before file: {remaining_quota:,}")

    # read csv
    try:
        df = pd.read_csv(file_path, encoding="latin1", low_memory=False)
    except UnicodeDecodeError:
        df = pd.read_csv(file_path, encoding="utf-8", low_memory=False)

    source_rows = len(df)
    print(f"[INFO] Source rows: {source_rows:,}")
    print(f"[INFO] Source cols: {list(df.columns)}")

    # apply global cap
    if source_rows > remaining_quota:
        df = df.iloc[:remaining_quota].copy()
        print(f"[WARN] File truncated to quota: {len(df):,} rows")

    # transform
    df = normalize_columns(df)
    df = cast_types(df)

    # align against SQL schema first
    df = align_to_destination(df, target_table)

    # fill technical fields after align
    df = enrich_technical_columns(df, file_name)

    # explicit fill for common NOT NULL technical fields
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    if "load_ts" in df.columns:
        df["load_ts"] = pd.to_datetime(df["load_ts"], errors="coerce").fillna(pd.Timestamp(now_utc))
    if "source_file" in df.columns:
        df["source_file"] = df["source_file"].fillna(file_name)

    # debug checks
    if "sale_date" in df.columns:
        print(f"[DEBUG] sale_date nulls: {int(df['sale_date'].isna().sum())}")
    if "invoice_no" in df.columns:
        print(f"[DEBUG] invoice_no nulls: {int(df['invoice_no'].isna().sum())} (can be normal for sales files)")

    # insert
    df.to_sql(
        name=target_table,
        con=engine,
        schema="dbo",
        if_exists="append",
        index=False,
        chunksize=5000
    )

    inserted = len(df)
    print(f"[OK] Loaded {inserted:,} rows into dbo.{target_table}")
    return inserted


def main():
    print(f"[INFO] DATA_DIR: {DATA_DIR}")
    files = glob.glob(os.path.join(DATA_DIR, "*.csv"))

    if not files:
        raise RuntimeError(f"No CSV files found in {DATA_DIR}")

    print(f"[INFO] Found {len(files)} csv files.")
    print(f"[INFO] Global max rows allowed: {MAX_TOTAL_ROWS:,}")

    truncate_staging()

    total_inserted = 0

    for f in files:
        remaining = MAX_TOTAL_ROWS - total_inserted
        if remaining <= 0:
            print("[INFO] Global cap reached. Stopping ingestion.")
            break

        inserted = load_csv(f, remaining_quota=remaining)
        total_inserted += inserted
        print(f"[INFO] Running total inserted: {total_inserted:,}")

    print(f"\n[DONE] Ingestion completed. Total inserted: {total_inserted:,} (cap={MAX_TOTAL_ROWS:,})")


if __name__ == "__main__":
    main()
