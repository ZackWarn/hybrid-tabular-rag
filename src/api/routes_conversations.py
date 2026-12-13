import logging
import os
import time
from typing import Literal, Optional

from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from pymongo import MongoClient
from pymongo.errors import PyMongoError

load_dotenv()

MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
MONGODB_DATABASE = os.getenv("MONGODB_DATABASE", "tabular_rag")
_mongo_client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=3000)

router = APIRouter()
logger = logging.getLogger(__name__)


class ConversationMessage(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    role: Literal["user", "assistant"]
    content: str
    intent: Optional[str] = None
    mode: Optional[str] = None


class ConversationPayload(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    createdAt: int
    messages: list[ConversationMessage]


def _collection():
    return _mongo_client[MONGODB_DATABASE]["conversations"]


def _history_unavailable() -> HTTPException:
    logger.exception("MongoDB conversation history is unavailable.")
    return HTTPException(
        status_code=503,
        detail=(
            "MongoDB conversation history is unavailable. "
            "Start the MongoDB service and verify MONGODB_URI."
        ),
    )


@router.get("")
def list_conversations():
    try:
        conversations = list(
            _collection()
            .find({}, {"_id": 0, "session_id": 1, "title": 1, "createdAt": 1, "messages": 1})
            .sort("updatedAt", -1)
        )
        return conversations
    except PyMongoError as error:
        raise _history_unavailable() from error


@router.put("/{session_id}")
def save_conversation(session_id: str, conversation: ConversationPayload):
    if not session_id or len(session_id) > 128:
        raise HTTPException(status_code=422, detail="Invalid conversation session ID.")

    document = {
        "session_id": session_id,
        "title": conversation.title,
        "createdAt": conversation.createdAt,
        "updatedAt": int(time.time() * 1000),
        "messages": [
            message.model_dump(exclude_none=True)
            for message in conversation.messages
        ],
    }

    try:
        _collection().update_one(
            {"session_id": session_id},
            {"$set": document},
            upsert=True,
        )
    except PyMongoError as error:
        raise _history_unavailable() from error

    return {"session_id": session_id, "saved": True}
