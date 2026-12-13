"""Wrappers for local Ollama generation and BGE-M3 embeddings."""
import json
import os
from typing import List, Optional

import requests
from transformers import AutoTokenizer, AutoModel

from src.rag.chunker import process_row
from src.rag.redaction import parse_redacted_records


class LocalLLM:
    def __init__(
        self,
        model_name: str = "llama3.2:3b",
        base_url: Optional[str] = None,
    ):
        self.model_name = model_name
        self.base_url = base_url or os.getenv(
            "OLLAMA_URL", "http://localhost:11434"
        )

    def generate(self, prompt: str) -> str:
        """
        Generate text using the local Ollama instance without requiring external API keys.
        """
        url = f"{self.base_url}/api/generate"
        payload = {
            "model": self.model_name,
            "prompt": prompt,
            "stream": False
        }
        
        response = requests.post(url, json=payload, timeout=300)
        response.raise_for_status()
        result = response.json()
        generated_text = result.get("response")
        if not isinstance(generated_text, str):
            raise RuntimeError("Ollama returned a response without generated text.")
        return generated_text


class EmbeddingModel:
    def __init__(self):
        """
        Initialize BGE-M3 for CPU execution.
        """
        try:
            # Note: For maximum i3 CPU performance, we would use optimum.onnxruntime here.
            # Using standard huggingface transformers as a reliable fallback.
            self.tokenizer = AutoTokenizer.from_pretrained("BAAI/bge-m3")
            self.model = AutoModel.from_pretrained("BAAI/bge-m3")
            self.model.eval()
        except ImportError as e:
            print(f"Dependencies missing for BGE-M3: {e}. Please ensure transformers and torch are installed.")

    def embed(self, text: str) -> List[float]:
        """
        Generate a normalized dense embedding vector for the given text using BGE-M3.
        """
        try:
            import torch
            inputs = self.tokenizer(text, return_tensors="pt", padding=True, truncation=True, max_length=512)
            with torch.no_grad():
                outputs = self.model(**inputs)
                # Extract the CLS token representation
                embeddings = outputs.last_hidden_state[:, 0, :]
                # Normalize the embeddings for cosine similarity search
                embeddings = torch.nn.functional.normalize(embeddings, p=2, dim=1)
                
            return embeddings[0].tolist()
        except Exception as e:
            print(f"Failed to generate embedding: {e}")
            return [0.0] * 1024 # Fallback dummy vector

class RedactorLLM:
    """Redact sensitive fields from retrieved records with a local LLM."""

    def __init__(
        self,
        model_name: str = "llama3.2:3b",
        base_url: Optional[str] = None,
    ):
        self._llm = LocalLLM(model_name=model_name, base_url=base_url)

    def redact(self, raw_chunks: list) -> list:
        prompt = (
            "You are a JSON redaction service. Return only a valid JSON array.\n"
            "Preserve every record and field. Replace values for fields whose "
            "names contain email, department, dept, or GPA with [REDACTED]. "
            "Also redact email addresses and GPA values in free text. "
            "Do not add, remove, or summarize records.\n\n"
            f"Records:\n{json.dumps(raw_chunks, ensure_ascii=False)}\n"
        )
        return parse_redacted_records(
            self._llm.generate(prompt), original_records=raw_chunks
        )


class ConsolidatedLLM:
    """Redact retrieved records, group them by topic, then generate an answer."""

    def __init__(
        self,
        model_name: str = "llama3.2:3b",
        base_url: str | None = None,
    ):
        self._redactor = RedactorLLM(model_name=model_name, base_url=base_url)
        self._llm = LocalLLM(model_name=model_name, base_url=base_url)

    def answer(self, raw_chunks: list, question: str) -> str:
        if not raw_chunks:
            return "I could not find any matching records."

        redacted_chunks = self._redactor.redact(raw_chunks)
        grouped_records: dict[str, list[str]] = {}
        ungrouped_records: list[str] = []

        for record in redacted_chunks:
            if isinstance(record, dict):
                topic = str(record.get("TOPIC", "")).strip()
                fields = {key: value for key, value in record.items() if key != "TOPIC"}
                row = process_row(fields or record)
            else:
                topic = ""
                row = str(record)

            if topic:
                grouped_records.setdefault(topic, []).append(row)
            else:
                ungrouped_records.append(row)

        context_parts = []
        for topic, rows in grouped_records.items():
            context_parts.append(f"[{topic}]\n" + "\n".join(f"- {row}" for row in rows))
        if ungrouped_records:
            context_parts.append(
                "[Other Records]\n"
                + "\n".join(f"- {row}" for row in ungrouped_records)
            )
        context = "\n\n".join(context_parts)
        prompt = (
            "You are a data lookup assistant. Answer using only the redacted "
            "records below. Select the topic that best matches the question, "
            "then return the requested information clearly. If the requested "
            "information is absent, say it was not found. Never infer or "
            "reconstruct redacted values.\n\n"
            f"Records:\n{context}\n\nQuestion: {question}\n\nAnswer:"
        )
        return self._llm.generate(prompt)
