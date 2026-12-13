from fastapi import APIRouter, UploadFile, File, Form, BackgroundTasks, HTTPException
from typing import List, Optional
import shutil
import os
import uuid
import json
import traceback
import psycopg2
import xmltodict

from src.config import DATABASE_URL
from src.rag.parser import DocumentParser
from src.rag.chunker import process_row
from src.rag.vector_store import VectorStore
from src.rag.models import EmbeddingModel, LocalLLM

router = APIRouter()
DATA_DIR = "data"
os.makedirs(DATA_DIR, exist_ok=True)

def process_document(file_id: str, file_path: str, filename: str):
    """
    Background task to process the document without blocking the server.
    """
    try:
        print(f"\n[FLOW: INGESTION] Background processing started for file '{filename}' (ID: {file_id})...")
        print(f"[FLOW: INGESTION] Step 1 -> Parsing document using DocumentParser...")
        parser = DocumentParser()
        llm = LocalLLM()
        embedder = EmbeddingModel()
        vector_store = VectorStore(DATABASE_URL)
        
        # 1. Parse document
        raw_chunks = parser.parse_document(file_path)
        
        if not raw_chunks:
            print(f"[FLOW: INGESTION] WARNING: 0 chunks extracted from '{filename}'.")
            with psycopg2.connect(DATABASE_URL) as conn:
                with conn.cursor() as cur:
                    cur.execute("UPDATE documents SET status = 'FAILED (No Data)' WHERE id = %s", (file_id,))
                conn.commit()
            return

        # 2. Chunk and insert
        print(f"[FLOW: INGESTION] Step 2 -> Generating embeddings and inserting into PostgreSQL vector store...")
        total_chunks = 0
        
        for raw_chunk in raw_chunks:
            c_type = raw_chunk["content_type"]
            c_json = raw_chunk["content_json"]
            
            # 3. Generate Embeddings and Store
            if c_type == "table_row":
                # Each row is its own chunk — embed its natural language summary
                text_to_embed = process_row(c_json)
                if not text_to_embed.strip():
                    continue

                embedding = embedder.embed(text_to_embed)
                vector_store.insert_chunk(
                    chunk_id=str(uuid.uuid4()),
                    doc_id=file_id,
                    source=filename,
                    content_type="table_row",
                    content_json=c_json,
                    embedding=embedding
                )
                total_chunks += 1
            elif c_type == "text":
                full_text = c_json.get("text", "")
                
                # Apply Recursive Character Splitting to long texts
                from src.rag.chunker import chunk_text
                sub_chunks = chunk_text(full_text, chunk_size=500, overlap=50)
                
                for sub_text in sub_chunks:
                    if not sub_text.strip():
                        continue
                        
                    embedding = embedder.embed(sub_text)
                    
                    vector_store.insert_chunk(
                        chunk_id=str(uuid.uuid4()),
                        doc_id=file_id,
                        source=filename,
                        content_type="text",
                        content_json={"text": sub_text},
                        embedding=embedding
                    )
                    total_chunks += 1
            
        print(f"[FLOW: INGESTION] Step 3 -> SUCCESS: Inserted {total_chunks} total chunks into database for '{filename}'.")
        
        # Update status to COMPLETED
        with psycopg2.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE documents SET status = 'COMPLETED' WHERE id = %s", (file_id,))
            conn.commit()
            
    except Exception as e:
        print(f"[FLOW: INGESTION] FAILED processing '{filename}': {e}")
        traceback.print_exc()
        with psycopg2.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE documents SET status = 'FAILED' WHERE id = %s", (file_id,))
            conn.commit()



@router.post("/upload")
async def upload_document(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    # Check if document already exists based on filename
    try:
        with psycopg2.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM documents WHERE filename = %s", (file.filename,))
                if cur.fetchone():
                    error_msg = f"A document with the name '{file.filename}' already exists."
                    print(f"[Upload Blocked] {error_msg}")
                    raise HTTPException(status_code=400, detail=error_msg)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

    file_id = str(uuid.uuid4())
    file_extension = os.path.splitext(file.filename)[1]
    file_path = os.path.join(DATA_DIR, f"{file_id}{file_extension}")
    
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
        
    # Insert initial document record with status "PROCESSING"
    try:
        with psycopg2.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO documents (id, filename, status) VALUES (%s, %s, %s)",
                    (file_id, file.filename, "PROCESSING")
                )
            conn.commit()
    except Exception as e:
        return {"error": f"Database error: {e}"}
        
    background_tasks.add_task(process_document, file_id, file_path, file.filename)
    
    return {"message": "Document uploaded and queued for processing.", "document_id": file_id}

def process_raw_data(doc_id: str, records: list, source_name: str):
    """
    embeds records and updates document status.
    """
    try:
        print(f"\n[FLOW: INGESTION] Starting raw data processing for source '{source_name}' (doc_id={doc_id})...")
        print(f"[FLOW: INGESTION] Step 1 -> Extracting records and formatting rows...")
        embedder = EmbeddingModel()
        vector_store = VectorStore(DATABASE_URL)
        total_chunks = 0
        print(f"[FLOW: INGESTION] Step 2 -> Generating embeddings and inserting into PostgreSQL vector store...")

        for record in records:
            # Ensure it's a dict for JSON processing, or wrap it
            c_json = record if isinstance(record, dict) else {"value": record}
            text_to_embed = process_row(record) if isinstance(record, dict) else str(record)

            if not text_to_embed.strip():
                continue

            embedding = embedder.embed(text_to_embed)
            vector_store.insert_chunk(
                chunk_id=str(uuid.uuid4()),
                doc_id=doc_id,
                source=source_name,
                content_type="table_row",
                content_json=c_json,
                embedding=embedding,
            )
            total_chunks += 1

        print(f"[FLOW: INGESTION] Step 3 -> SUCCESS: Inserted {total_chunks} chunks for '{source_name}'.")
        with psycopg2.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE documents SET status = 'COMPLETED' WHERE id = %s", (doc_id,))
            conn.commit()

    except Exception as e:
        print(f"[FLOW: INGESTION] FAILED processing raw source '{source_name}': {e}")
        traceback.print_exc()
        with psycopg2.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE documents SET status = 'FAILED' WHERE id = %s", (doc_id,))
            conn.commit()


def _extract_record_list(data) -> list:
    """
     handles standard single/multiple JSON and XML.
    """
    # 1. Multiple JSON (Standard Array)
    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        # 2. Check for XML wrapper tags
        if len(data) == 1:
            root_val = list(data.values())[0]
            
            # (a) Multiple XML inside a root tag (e.g. <root><item>..</item><item>..</item></root>)
            if isinstance(root_val, list):
                return root_val
            
            # (b) Nested Multiple XML (e.g. <records><record>..</record><record>..</record></records>)
            if isinstance(root_val, dict) and len(root_val) == 1:
                inner_val = list(root_val.values())[0]
                if isinstance(inner_val, list):
                    return inner_val

        # 3. Single JSON or Single XML (returns as list of 1)
        return [data]

    # Fallback for primitive types
    return [data]


@router.post("/upload-raw")
async def upload_raw_data(
    background_tasks: BackgroundTasks,
    raw_text: Optional[str] = Form(None),
    source_name: Optional[str] = Form(None),
):
    """
    for ingesting raw JSON or XML text payloads.
    """
    if not raw_text or not raw_text.strip():
        raise HTTPException(status_code=400, detail="No raw text provided.")

    text = raw_text.strip()
    is_xml = text.startswith("<")
    fmt = "xml" if is_xml else "json"
    resolved_source = source_name.strip() if source_name and source_name.strip() else f"Pasted_{fmt.upper()}_Data"

    # --- Parse ---
    try:
        if fmt == "json":
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError as original_error:
                # Handle Multiple JSON formatted as NDJSON (lines)
                lines = [line.strip() for line in text.splitlines() if line.strip()]
                if len(lines) > 1:
                    try:
                        parsed = [json.loads(line) for line in lines]
                    except json.JSONDecodeError:
                        raise original_error
                else:
                    raise original_error
        else:
            parsed = xmltodict.parse(text)

    except Exception as parse_err:
        raise HTTPException(status_code=422, detail=f"Failed to parse as {fmt.upper()}: {parse_err}")

    # --- Extract ---
    records = _extract_record_list(parsed)
    if not records:
        raise HTTPException(status_code=422, detail="No valid records found in payload.")

    # --- Register & Queue ---
    doc_id = str(uuid.uuid4())
    try:
        with psycopg2.connect(DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO documents (id, filename, status) VALUES (%s, %s, %s)",
                    (doc_id, resolved_source, "PROCESSING"),
                )
            conn.commit()
    except Exception as db_err:
        raise HTTPException(status_code=500, detail=f"Database error: {db_err}")

    background_tasks.add_task(process_raw_data, doc_id, records, resolved_source)

    return {
        "message": "Source queued for processing.",
        "document_id": doc_id,
        "records_found": len(records)
    }