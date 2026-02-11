import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()
conn_str = os.getenv("SQL_CONN_STR")
if not conn_str:
    raise ValueError("Missing SQL_CONN_STR")

engine = create_engine(conn_str, fast_executemany=True)

with engine.connect() as conn:
    version = conn.execute(text("SELECT @@VERSION")).scalar()
    db_name = conn.execute(text("SELECT DB_NAME()")).scalar()
    print("Connected OK")
    print("DB:", db_name)
    print("SQL Server:", str(version)[:120], "...")
