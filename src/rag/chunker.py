"""
Text chunking and table summarizing logic.
"""
from typing import Dict, List, Any
import json
from langchain_text_splitters import RecursiveCharacterTextSplitter

def chunk_text(text: str, chunk_size: int = 500, overlap: int = 50) -> List[str]:
    """
    Safely chunk text using a Recursive Character Text Splitter approach.
    It attempts to split on paragraphs \n\n, then sentences \n or ., then words, then characters.
    """
    if not text:
        return []

    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=overlap,
        separators=["\n\n", "\n", ". ", " ", ""]
    )

    final_chunks = text_splitter.split_text(text)
    return final_chunks

def process_row(row: dict) -> str:
    """
    Convert a single table row dict into a natural language string for embedding.
    Example: {"Name": "Alice", "Dept": "Engineering"} -> "Name: Alice, Dept: Engineering"
    """
    if not row:
        return ""
    return ", ".join(f"{k}: {v}" for k, v in row.items())
