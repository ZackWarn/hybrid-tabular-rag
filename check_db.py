import psycopg2
import json

from src.config import DATABASE_URL

def check_db():
    print("=== Checking Documents ===")
    with psycopg2.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, filename, status FROM documents")
            docs = cur.fetchall()
            for doc in docs:
                print(f"Doc: {doc}")

            print("\n=== Checking Document Chunks ===")
            cur.execute("SELECT id, document_id, content_type, content_json FROM document_chunks LIMIT 5")
            chunks = cur.fetchall()
            if not chunks:
                print("No chunks found.")
            for chunk in chunks:
                print(f"Chunk ID: {chunk[0]}, Doc ID: {chunk[1]}")
                print(f"Content: {json.dumps(chunk[3])[:100]}...")

            print("\n=== Checking Chat Logs ===")
            cur.execute("SELECT id, session_id, question, chunks FROM chat_logs ORDER BY created_at DESC LIMIT 1")
            logs = cur.fetchall()
            if not logs:
                print("No chat logs found.")
            for log in logs:
                print(f"Session ID: {log[1]}")
                print(f"Question: {log[2]}")
                try:
                    chunks_data = log[3]
                    if isinstance(chunks_data, str):
                        chunks_data = json.loads(chunks_data)
                    print(f"First chunk logged: {json.dumps(chunks_data[0]) if chunks_data else 'None'}")
                except Exception as e:
                    print(f"Could not parse chunks: {e}")

if __name__ == "__main__":
    check_db()
