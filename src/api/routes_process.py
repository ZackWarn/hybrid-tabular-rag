"""Unified /api/process endpoint with semantic and hybrid retrieval modes.
Supports two search modes (selected via Settings page):
  - 'semantic' → pgvector <=> operator (DB-level search)
  - 'custom'   → BM25 + dense cosine, fused by reciprocal rank fusion
Both query modes redact records before answer generation.
Also handles:
  - DATA intent → parse/structure → embed → store
  - FILE intent → Docling parse → embed → store
"""
from fastapi import APIRouter, UploadFile, File, Form, BackgroundTasks, HTTPException
from typing import Optional
import os, uuid, json, shutil, traceback
import logging
import psycopg2
import numpy as np
from rank_bm25 import BM25Okapi

from src.config import DATABASE_URL
from src.rag.vector_store import VectorStore
from src.rag.models import EmbeddingModel, LocalLLM, ConsolidatedLLM
from src.rag.parser import DocumentParser
from src.rag.chunker import process_row
from src.rag.redaction import redact_sensitive_values
from src.rag.retrieval import (
    RETRIEVAL_TOP_K,
    chunk_search_text,
    reciprocal_rank_fusion,
    tokenize_with_ngrams,
)

DATA_DIR = "data"

router = APIRouter(redirect_slashes=False)
logger = logging.getLogger(__name__)


def _redacted_results(results: list) -> list:
    return [
        {
            **result,
            "content_json": redact_sensitive_values(result.get("content_json", {})),
        }
        for result in results
    ]


# ─── Intent Gatekeeper ───────────────────────────────────────────────
def _extract_all_json_objects(text: str) -> list:
    """Extract all valid JSON dictionaries or lists embedded anywhere in a text string."""
    decoder = json.JSONDecoder()
    idx = 0
    results = []
    length = len(text)
    while idx < length:
        pos_obj = text.find('{', idx)
        pos_arr = text.find('[', idx)
        if pos_obj == -1 and pos_arr == -1:
            break
        if pos_obj == -1:
            start = pos_arr
        elif pos_arr == -1:
            start = pos_obj
        else:
            start = min(pos_obj, pos_arr)

        try:
            obj, end_idx = decoder.raw_decode(text, start)
            if isinstance(obj, (dict, list)) and len(obj) > 0:
                results.append(obj)
            idx = end_idx
        except json.JSONDecodeError:
            idx = start + 1
    return results


def classify_intent(message: str, has_file: bool) -> str:
    """
    Hybrid intent classifier (heuristic-first, no LLM overhead).
    Returns: 'QUERY', 'DATA', or 'FILE'
    """
    if has_file:
        return "FILE"

    text = message.strip()

    # Heuristic: Embedded JSON objects or arrays (even if surrounded by words or multiple blocks)
    if _extract_all_json_objects(text):
        return "DATA"

    # Heuristic: XML
    if text.startswith("<") and ">" in text:
        return "DATA"

    # Heuristic: Multi-line key-value blocks
    lines = text.strip().splitlines()
    if len(lines) >= 3:
        kv_count = sum(1 for line in lines if ":" in line and len(line.split(":")) == 2)
        if kv_count >= len(lines) * 0.6:
            return "DATA"

    # Heuristic: NDJSON (multiple JSON lines)
    if len(lines) >= 2:
        try:
            for line in lines[:3]:
                json.loads(line.strip())
            return "DATA"
        except (json.JSONDecodeError, ValueError):
            pass

    return "QUERY"


# ═══════════════════════════════════════════════════════════════════════
# HELPER TO LOG TOP 10 CHUNKS IN TERMINAL
# ═══════════════════════════════════════════════════════════════════════
def _log_top_10_chunks(mode_label: str, results: list):
    top_results = results[:RETRIEVAL_TOP_K]
    print(f"\n--- [TOP {len(top_results)} RETRIEVED CHUNKS | {mode_label}] ---")
    for i, res in enumerate(top_results):
        sim = res.get("similarity", "N/A")
        if isinstance(sim, (float, int)):
            sim_str = f"{sim:.4f}"
        else:
            sim_str = str(sim)
        c_type = res.get("content_type", "unknown")
        source = res.get("source", "N/A")
        c_json = redact_sensitive_values(res.get("content_json", {}))
        print(f"#{i+1:02d} | Sim: {sim_str} | Type: {c_type} | Source: {source}")
        print(f"     Data: {json.dumps(c_json, ensure_ascii=False)}")
    print("--------------------------------------------------\n")


# ═══════════════════════════════════════════════════════════════════════
# CHUNK SEARCH HELPERS
# ═══════════════════════════════════════════════════════════════════════
def _search_semantic_chunks(message: str) -> list:
    print(f"[FLOW: RETRIEVAL] Step 1 -> Embedding query with local BGE-M3 model...")
    embedder = EmbeddingModel()
    vector_store = VectorStore(DATABASE_URL)
    query_embedding = embedder.embed(message)
    print(f"[FLOW: RETRIEVAL] Step 2 -> Executing database-level vector search (pgvector <=> operator)...")
    results = vector_store.search(query_embedding, top_k=RETRIEVAL_TOP_K)[:RETRIEVAL_TOP_K]
    print(f"[FLOW: RETRIEVAL] Step 3 -> Retrieved {len(results)} chunks from PostgreSQL vector store.")
    _log_top_10_chunks("Semantic pgvector <=>", results)
    return results

def _search_custom_chunks(message: str) -> list:
    print(f"[FLOW: RETRIEVAL] Step 1 -> Embedding query with local BGE-M3 model...")
    embedder = EmbeddingModel()
    query_vec = np.array(embedder.embed(message), dtype=np.float32)
    print(f"[FLOW: RETRIEVAL] Step 2 -> Fetching ALL raw chunk embeddings from PostgreSQL (no pgvector operator)...")

    with psycopg2.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, document_id, source, content_type, content_json,
                embedding::text
                FROM document_chunks
                """
            )
            rows = cur.fetchall()

    print(f"[FLOW: RETRIEVAL] Step 3 -> Fetched {len(rows)} total chunks. Computing dense and BM25 rankings...")
    if not rows:
        return []

    def parse_embedding(emb_text: str) -> np.ndarray:
        cleaned = emb_text.strip()[1:-1]
        return np.array([float(x) for x in cleaned.split(",")], dtype=np.float32)

    def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
        denom = (np.linalg.norm(a) * np.linalg.norm(b))
        if denom == 0:
            return 0.0
        return float(np.dot(a, b) / denom)

    records = []
    dense_scores = []
    tokenized_documents = []
    for row in rows:
        chunk_id, doc_id, filename, c_type, c_json, emb_text = row
        chunk_vec = parse_embedding(emb_text)
        dense_scores.append(cosine_similarity(query_vec, chunk_vec))
        tokenized_documents.append(
            tokenize_with_ngrams(chunk_search_text(c_type, c_json))
        )
        records.append((chunk_id, doc_id, filename, c_type, c_json))

    query_tokens = tokenize_with_ngrams(message)
    if query_tokens and any(tokenized_documents):
        lexical_scores = BM25Okapi(tokenized_documents).get_scores(query_tokens)
    else:
        lexical_scores = np.zeros(len(records), dtype=np.float32)

    ranked = reciprocal_rank_fusion(
        dense_scores, lexical_scores, top_k=RETRIEVAL_TOP_K
    )
    results = []
    for index, fused_score, dense_rank, lexical_rank in ranked[:RETRIEVAL_TOP_K]:
        chunk_id, doc_id, filename, c_type, c_json = records[index]
        results.append({
            "chunk_id": chunk_id,
            "document_id": doc_id,
            "source": filename,
            "content_type": c_type,
            "content_json": c_json,
            "similarity": round(dense_scores[index], 6),
            "rrf_score": round(fused_score, 6),
            "dense_rank": dense_rank,
            "lexical_rank": lexical_rank,
        })

    _log_top_10_chunks("Custom BM25 + dense cosine + RRF", results)
    return results

# ═══════════════════════════════════════════════════════════════════════
# SEMANTIC MODE — pgvector <=> operator, 1× Llama direct answer
# ═══════════════════════════════════════════════════════════════════════
def handle_query_semantic(message: str, session_id: Optional[str] = None) -> dict:
    llm = ConsolidatedLLM()
    results = _search_semantic_chunks(message)
    raw_chunks = [result["content_json"] for result in results]
    answer = llm.answer(raw_chunks, message)
    safe_results = _redacted_results(results)
    print(f"[FLOW: LOGGING] Saving chat record and session ID ({session_id or 'N/A'}) to database...")
    _log_chat(message, "SEMANTIC_PGVECTOR", answer, safe_results, session_id=session_id)

    return {"intent": "QUERY", "mode": "semantic", "response": answer, "chunks": safe_results}


# ═══════════════════════════════════════════════════════════════════════
# CUSTOM MODE — BM25 + dense cosine fused with reciprocal rank fusion
# ═══════════════════════════════════════════════════════════════════════
def handle_query_custom(message: str, session_id: Optional[str] = None) -> dict:
    consolidated = ConsolidatedLLM()
    results = _search_custom_chunks(message)

    print(f"[FLOW: GENERATION] Step 1 -> Preparing raw JSON chunks for ConsolidatedLLM...")
    raw_chunks = [r["content_json"] for r in results]
    print(f"[FLOW: GENERATION] Step 2 -> Redacting records and generating an answer...")
    answer = consolidated.answer(raw_chunks, message)
    print(f"[FLOW: GENERATION] Step 3 -> Custom answer generated successfully.")
    safe_results = _redacted_results(results)
    print(f"[FLOW: LOGGING] Saving chat record and session ID ({session_id or 'N/A'}) to database...")
    _log_chat(message, "CUSTOM_BM25_DENSE_RRF", answer, safe_results, session_id=session_id)

    return {"intent": "QUERY", "mode": "custom", "response": answer, "chunks": safe_results}


# ─── DATA Handler ─────────────────────────────────────────────────────
def handle_data_structuring(raw_text: str) -> dict:
    """Parse raw text -> extract JSON array -> embed -> store."""
    print(f"[FLOW: INGESTION] Step 1 -> Parsing and structuring raw data payload...")
    llm = LocalLLM()
    text = raw_text.strip()
    structured = None

    extracted = _extract_all_json_objects(text)
    if extracted:
        structured = []
        for item in extracted:
            if isinstance(item, list):
                structured.extend(item)
            else:
                structured.append(item)
    elif text.startswith("<") and structured is None:
        try:
            import xmltodict
            parsed = xmltodict.parse(text)
            if isinstance(parsed, dict) and len(parsed) == 1:
                root_val = list(parsed.values())[0]
                if isinstance(root_val, list):
                    structured = root_val
                elif isinstance(root_val, dict) and len(root_val) == 1:
                    inner = list(root_val.values())[0]
                    structured = inner if isinstance(inner, list) else [root_val]
                else:
                    structured = [root_val]
            else:
                structured = [parsed]
        except Exception:
            pass

    if structured is None:
        import re
        prompt = (
            "Extract structured records from the following raw text.\n"
            "Return a JSON array of objects. Output ONLY the JSON array, no explanation.\n\n"
            f"Raw text:\n{text}\n\nJSON array:"
        )
        response = llm.generate(prompt)
        response = re.sub(r"```json|```", "", response).strip()
        try:
            structured = json.loads(response)
            if isinstance(structured, dict):
                structured = [structured]
        except json.JSONDecodeError:
            return {"intent": "DATA", "response": "❌ Failed to extract records.", "records_stored": 0}

    if not structured:
        return {"intent": "DATA", "response": "No records found.", "records_stored": 0}

    print(f"[FLOW: INGESTION] Step 2 -> Generating vector embeddings and inserting into PostgreSQL...")
    doc_id = str(uuid.uuid4())
    source_name = "Chat_Pasted_Data"

    try:
        with psycopg2.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO documents (id, filename, status) VALUES (%s, %s, %s)",
                    (doc_id, source_name, "PROCESSING"))
            conn.commit()
    except Exception as e:
        return {"intent": "DATA", "response": f"Database error: {e}", "records_stored": 0}

    embedder = EmbeddingModel()
    vector_store = VectorStore(DATABASE_URL)
    count = 0

    for record in structured:
        c_json = record if isinstance(record, dict) else {"value": record}
        text_to_embed = process_row(record) if isinstance(record, dict) else str(record)
        if not text_to_embed.strip():
            continue
        embedding = embedder.embed(text_to_embed)
        vector_store.insert_chunk(
            chunk_id=str(uuid.uuid4()), doc_id=doc_id, source=source_name,
            content_type="table_row", content_json=c_json, embedding=embedding)
        count += 1

    with psycopg2.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE documents SET status = 'COMPLETED' WHERE id = %s", (doc_id,))
        conn.commit()

    print(f"[FLOW: INGESTION] Step 3 -> Successfully stored {count} records.")
    return {
        "intent": "DATA",
        "response": f"✅ Stored {count} records. They are now searchable.",
        "records_stored": count
    }


# ─── FILE Handler ────────────────────────────────────────────────────
def process_file_background(file_id: str, file_path: str, filename: str):
    """Background: Docling parse → chunk → embed → store."""
    try:
        print(f"\n[FLOW: INGESTION] Background task started for file '{filename}' (ID: {file_id})...")
        print(f"[FLOW: INGESTION] Step 1 -> Parsing document using DocumentParser...")
        parser = DocumentParser()
        embedder = EmbeddingModel()
        vector_store = VectorStore(DATABASE_URL)

        raw_chunks = parser.parse_document(file_path)
        if not raw_chunks:
            print(f"[FLOW: INGESTION] WARNING: 0 chunks extracted from '{filename}'.")
            with psycopg2.connect(DATABASE_URL) as conn:
                with conn.cursor() as cur:
                    cur.execute("UPDATE documents SET status = 'FAILED (No Data)' WHERE id = %s", (file_id,))
                conn.commit()
            return

        print(f"[FLOW: INGESTION] Step 2 -> Generating vector embeddings and inserting into PostgreSQL...")
        total = 0
        for raw_chunk in raw_chunks:
            c_type = raw_chunk["content_type"]
            c_json = raw_chunk["content_json"]

            if c_type == "table_row":
                text_to_embed = process_row(c_json)
                if not text_to_embed.strip():
                    continue
                embedding = embedder.embed(text_to_embed)
                vector_store.insert_chunk(
                    chunk_id=str(uuid.uuid4()), doc_id=file_id, source=filename,
                    content_type="table_row", content_json=c_json, embedding=embedding)
                total += 1
            elif c_type == "text":
                from src.rag.chunker import chunk_text
                for sub in chunk_text(c_json.get("text", ""), chunk_size=500, overlap=50):
                    if not sub.strip():
                        continue
                    embedding = embedder.embed(sub)
                    vector_store.insert_chunk(
                        chunk_id=str(uuid.uuid4()), doc_id=file_id, source=filename,
                        content_type="text", content_json={"text": sub}, embedding=embedding)
                    total += 1

        with psycopg2.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE documents SET status = 'COMPLETED' WHERE id = %s", (file_id,))
            conn.commit()
        print(f"[FLOW: INGESTION] Step 3 -> SUCCESS: Ingested {total} total chunks for '{filename}'.")
    except Exception as e:
        print(f"[FLOW: INGESTION] FAILED processing '{filename}': {e}")
        traceback.print_exc()
        with psycopg2.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE documents SET status = 'FAILED' WHERE id = %s", (file_id,))
            conn.commit()


# ─── Logger ──────────────────────────────────────────────────────────
def _log_chat(question, sql_tag, answer, chunks, session_id=None):
    try:
        with psycopg2.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO chat_logs (id, session_id, question, sql_query, answer, chunks) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (str(uuid.uuid4()), session_id, question, sql_tag, answer, json.dumps(chunks)))
            conn.commit()
    except Exception as e:
        print(f"[Log] Failed: {e}")


# ─── Unified Endpoint ────────────────────────────────────────────────
@router.post("/")
async def process(
    background_tasks: BackgroundTasks,
    message: Optional[str] = Form(None),
    mode: Optional[str] = Form("semantic"),
    session_id: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
):
    """
    Unified entry point.
    - message: user text (query or raw data)
    - mode: 'semantic' (pgvector) or 'custom' (numpy cosine)
    - session_id: unique chat session identifier from frontend
    - file: optional file attachment
    """
    has_file = file is not None and file.filename
    text = (message or "").strip()

    if not text and not has_file:
        return {"intent": "NONE", "response": "Please provide a message or attach a file.", "chunks": []}

    try:
        intent = classify_intent(text, has_file)
        print(f"\n===============================================================================")
        print(f"[FLOW: ROUTING] Step 1 -> Incoming Request on /api/process (Session: {session_id or 'N/A'}, Mode: '{mode}')")
        print(f"[FLOW: ROUTING] Step 2 -> Intent Classified as -> '{intent}' (Has File: {has_file})")
        print(f"===============================================================================")

        if intent == "FILE":
            file_id = str(uuid.uuid4())
            ext = os.path.splitext(file.filename)[1]
            file_path = os.path.join(DATA_DIR, f"{file_id}{ext}")
            os.makedirs(DATA_DIR, exist_ok=True)

            with open(file_path, "wb") as buffer:
                shutil.copyfileobj(file.file, buffer)

            with psycopg2.connect(DATABASE_URL) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO documents (id, filename, status) VALUES (%s, %s, %s)",
                        (file_id, file.filename, "PROCESSING"))
                conn.commit()

            background_tasks.add_task(process_file_background, file_id, file_path, file.filename)
            return {
                "intent": "FILE",
                "response": f"📄 '{file.filename}' uploaded and queued for processing.",
                "document_id": file_id
            }

        elif intent == "DATA":
            return handle_data_structuring(text)

        else:  # QUERY
            if mode == "custom":
                return handle_query_custom(text, session_id=session_id)
            else:
                return handle_query_semantic(text, session_id=session_id)

    except HTTPException:
            raise
    except Exception as e:
            logger.exception("Failed to process request.")
            raise HTTPException(status_code=500, detail="Failed to process request.") from e


@router.post("/search")
async def search_only(
    message: Optional[str] = Form(None),
    mode: Optional[str] = Form("semantic"),
):
    """
    Fast chunk retrieval endpoint (no LLM generation).
    Returns top 10 retrieved chunks in < 100ms so frontend can log/display document info while thinking!
    """
    text = (message or "").strip()
    if not text:
        return {"chunks": []}
    try:
        # Only perform embedding and retrieval if the intent is actually a QUERY
        if classify_intent(text, False) != "QUERY":
            return {"chunks": []}

        if mode == "custom":
            results = _search_custom_chunks(text)
        else:
            results = _search_semantic_chunks(text)
        return {"chunks": _redacted_results(results)}
    except Exception as e:
        logger.exception("Chunk search failed.")
        raise HTTPException(status_code=500, detail="Chunk search failed.") from e
