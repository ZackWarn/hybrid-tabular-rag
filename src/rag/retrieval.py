import re
from typing import Sequence

RETRIEVAL_TOP_K = 10


def tokenize_with_ngrams(text: str) -> list[str]:
    tokens = re.findall(r"\w+", text.lower())
    bigrams = [f"{left}_{right}" for left, right in zip(tokens, tokens[1:])]
    return tokens + bigrams


def chunk_search_text(content_type: str, content: object) -> str:
    if isinstance(content, dict):
        if content_type == "table_row":
            return " ".join(
                f"{key} {value}" for key, value in content.items()
            )
        return " ".join(str(value) for value in content.values())
    return str(content)


def reciprocal_rank_fusion(
    dense_scores: Sequence[float],
    lexical_scores: Sequence[float],
    top_k: int = RETRIEVAL_TOP_K,
    rank_constant: int = 60,
) -> list[tuple[int, float, int, int]]:
    if len(dense_scores) != len(lexical_scores):
        raise ValueError("Dense and lexical score lists must have equal length.")
    if top_k < 1:
        raise ValueError("top_k must be greater than zero.")
    if rank_constant < 0:
        raise ValueError("rank_constant cannot be negative.")
    if not dense_scores:
        return []

    dense_order = sorted(
        range(len(dense_scores)), key=lambda index: dense_scores[index], reverse=True
    )
    lexical_order = sorted(
        range(len(lexical_scores)),
        key=lambda index: lexical_scores[index],
        reverse=True,
    )
    dense_ranks = {
        index: rank for rank, index in enumerate(dense_order, start=1)
    }
    lexical_ranks = {
        index: rank for rank, index in enumerate(lexical_order, start=1)
    }

    fused = []
    for index in range(len(dense_scores)):
        dense_rank = dense_ranks[index]
        lexical_rank = lexical_ranks[index]
        score = (1 / (rank_constant + dense_rank)) + (
            1 / (rank_constant + lexical_rank)
        )
        fused.append((index, score, dense_rank, lexical_rank))

    return sorted(fused, key=lambda item: item[1], reverse=True)[:top_k]
