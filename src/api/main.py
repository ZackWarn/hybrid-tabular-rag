from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import os

from src.api.routes_ingest import router as ingest_router
from src.api.routes_chat import router as chat_router
from src.api.routes_documents import router as documents_router
from src.api.routes_process import router as process_router
from src.api.routes_conversations import router as conversations_router


app = FastAPI(title="Tabular RAG API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ingest_router, prefix="/api/ingest", tags=["Ingest"])
app.include_router(chat_router, prefix="/api/chat", tags=["Chat"])
app.include_router(documents_router, prefix="/api/documents", tags=["Documents"])
app.include_router(process_router, prefix="/api/process", tags=["Process"])
app.include_router(
    conversations_router,
    prefix="/api/conversations",
    tags=["Conversations"],
)

