import psycopg2
import sys

from src.config import DATABASE_URL

def setup():
    try:
        conn = psycopg2.connect(DATABASE_URL)
        conn.autocommit = True
        with conn.cursor() as cur:
            with open("database/schema.sql", "r") as f:
                cur.execute(f.read())
        print("SUCCESS: Schema successfully applied!")
        conn.close()
    except Exception as e:
        print(f"FAILED: {e}")
        sys.exit(1)

if __name__ == "__main__":
    setup()
