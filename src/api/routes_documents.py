from fastapi import APIRouter
import psycopg2
from datetime import datetime, timezone 
from src.config import DATABASE_URL

router = APIRouter()

@router.get("")
async def list_documents():
    """
    Fetch and return list of documents and their status from database.
    """
    try:
        docs = []
        with psycopg2.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                # Count chunks per document, but deduplicate by filename (keeping the most recent upload)
                cur.execute("""
                    SELECT sub.id, sub.filename, sub.ingested_at, sub.status, sub.chunk_count
                    FROM (
                        SELECT DISTINCT ON (d.filename)
                            d.id, d.filename, d.ingested_at, d.status, COUNT(c.id) as chunk_count
                        FROM documents d
                        LEFT JOIN document_chunks c ON d.id = c.document_id
                        GROUP BY d.id, d.filename, d.ingested_at, d.status
                        ORDER BY d.filename, d.ingested_at DESC
                    ) sub
                    ORDER BY sub.ingested_at DESC
                """)
                rows = cur.fetchall()
                
            for r in rows:
                raw_time = r[2]
                
                if isinstance(raw_time, datetime):
                    formatted_time = raw_time.isoformat() 
                else:
                    formatted_time = str(raw_time)
                docs.append({
                    "id": str(r[0]),
                    "filename": r[1],
                    "ingested_at": formatted_time,
                    "status": r[3],
                    "chunk_count": r[4]
                })
        return docs
    except Exception as e:
        print(f"Error fetching docs: {e}")
        return []
