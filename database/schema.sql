CREATE EXTENSION IF NOT EXISTS vector;

-- RAG Storage
CREATE TABLE IF NOT EXISTS documents (
    id UUID PRIMARY KEY,
    filename TEXT,
    ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status TEXT
);

CREATE TABLE IF NOT EXISTS document_chunks (
    id UUID PRIMARY KEY,
    document_id UUID REFERENCES documents(id),
    source TEXT,
    content_type TEXT, -- Currently 'text' or 'table'. Future: 'image', 'ocr_table'
    content_json JSONB, -- The raw chunk text or full table JSON
    embedding vector(1024) -- BGE-M3 dimensions
);

-- Chat Logging
CREATE TABLE IF NOT EXISTS chat_logs (
    id UUID PRIMARY KEY,
    session_id TEXT,
    question TEXT,
    sql_query TEXT,
    answer TEXT,
    chunks JSONB,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
