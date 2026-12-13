from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
import logging

from src.config import DATABASE_URL
from src.rag.models import ConsolidatedLLM
from src.api.routes_process import (
    _redacted_results,
    _search_custom_chunks,
    _search_semantic_chunks,
)

import psycopg2
import uuid
import json

router = APIRouter()
logger = logging.getLogger(__name__)

class ChatRequest(BaseModel):
    session_id: str
    message: str

def log_chat(db_url, question, sql_query, answer, chunks, session_id=None):
    with psycopg2.connect(db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO chat_logs (id, session_id, question, sql_query, answer, chunks) VALUES (%s, %s, %s, %s, %s, %s)", 
                (str(uuid.uuid4()), session_id, question, sql_query, answer, json.dumps(chunks))
            )
        conn.commit()


@router.post("/")
async def chat(request: ChatRequest):
    try:
        results = _search_semantic_chunks(request.message)
        answer = ConsolidatedLLM().answer(
            [result["content_json"] for result in results],
            request.message,
        )
        safe_results = _redacted_results(results)
        log_chat(
            DATABASE_URL,
            request.message,
            "SEMANTIC_PGVECTOR",
            answer,
            safe_results,
            session_id=request.session_id,
        )
        return {"response": answer, "chunks": safe_results}
    except Exception as error:
        logger.exception("Semantic chat request failed.")
        raise HTTPException(
            status_code=500, detail="Semantic chat request failed."
        ) from error

@router.post("/custom")
async def chat_custom(request: ChatRequest):
    try:
        results = _search_custom_chunks(request.message)
        answer = ConsolidatedLLM().answer(
            [result["content_json"] for result in results],
            request.message,
        )
        safe_results = _redacted_results(results)
        log_chat(
            DATABASE_URL,
            request.message,
            "CUSTOM_BM25_DENSE_RRF",
            answer,
            safe_results,
            session_id=request.session_id,
        )
        return {"response": answer, "chunks": safe_results}
    except Exception as error:
        logger.exception("Custom chat request failed.")
        raise HTTPException(
            status_code=500, detail="Custom chat request failed."
        ) from error
