

"""
Logic to interact with pgvector and PostgreSQL.
"""
import psycopg2
from pgvector.psycopg2 import register_vector
import json
from typing import List, Dict, Any

from src.rag.retrieval import RETRIEVAL_TOP_K

class VectorStore:
    def __init__(self, db_url: str):
        """
        Initialize database connection and register pgvector.
        """
        self.db_url = db_url
        self.conn = psycopg2.connect(self.db_url)
        # Register pgvector extension to seamlessly handle vector arrays
        register_vector(self.conn)
    
    def insert_chunk(self, chunk_id: str, doc_id: str, source: str, content_type: str, content_json: dict, embedding: list):
        """
        Insert a document chunk (and its embedding) into the vector database.
        """
        with self.conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO document_chunks (id, document_id, source, content_type, content_json, embedding)
                VALUES (%s, %s, %s, %s, %s, %s::vector)
                """,
                (chunk_id, doc_id, source, content_type, json.dumps(content_json), embedding)
            )
        self.conn.commit()
        
    def search(self, query_embedding: list, top_k: int = RETRIEVAL_TOP_K) -> List[Dict[str, Any]]:
        """
        Execute pgvector cosine similarity search (<=>).
        """
        if top_k < 1:
            raise ValueError("top_k must be greater than zero.")

        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, document_id, source, content_type, content_json,
                       1 - (embedding <=> %s::vector) AS similarity
                FROM document_chunks
                ORDER BY embedding <=> %s::vector
                LIMIT %s
                """,
                (query_embedding, query_embedding, top_k)
            )
            results = cur.fetchall()

        return [
            {
                "chunk_id":    row[0],
                "document_id": row[1],
                "source":      row[2],
                "content_type": row[3],
                "content_json": row[4],
                "similarity":  row[5]
            }
            for row in results[:top_k]
        ]


