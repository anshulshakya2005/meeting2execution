import os
import re
from functools import lru_cache
from typing import Iterable

import numpy as np

EMBEDDING_MODEL_NAME = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
EMBEDDING_DIM = int(os.getenv("EMBEDDING_DIM", "384"))


@lru_cache(maxsize=1)
def _get_model():
    from fastembed import TextEmbedding

    # Keep thread count low to minimize ONNX arena memory usage on constrained hosts
    return TextEmbedding(model_name=EMBEDDING_MODEL_NAME, threads=1)


def normalize_vector(vec: Iterable[float]) -> list[float]:
    arr = np.asarray(list(vec), dtype=np.float32)
    norm = float(np.linalg.norm(arr))
    if norm > 0.0:
        arr = arr / norm
    return arr.tolist()


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Generate L2-normalized dense embeddings for a batch of texts."""
    if not texts:
        return []

    cleaned = [t.strip() if t and t.strip() else " " for t in texts]
    model = _get_model()
    raw_embeddings = list(model.embed(cleaned))
    return [normalize_vector(vec) for vec in raw_embeddings]


def embed_text(text: str) -> list[float]:
    """Generate a single L2-normalized embedding vector."""
    return embed_texts([text])[0]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two embedding vectors."""
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom == 0.0:
        return 0.0
    return float(np.dot(va, vb) / denom)


def chunk_text(
    text: str,
    chunk_size: int = 600,
    overlap: int = 100
) -> list[str]:
    """Split transcript text into overlapping chunks along sentence/line boundaries."""
    normalized = re.sub(r"\r\n?", "\n", (text or "").strip())
    if not normalized:
        return []

    if len(normalized) <= chunk_size:
        return [normalized]

    # Split into natural segments (paragraphs/lines/sentences)
    segments = [
        seg.strip()
        for seg in re.split(r"(?<=[.!?])\s+|\n+", normalized)
        if seg.strip()
    ]

    chunks: list[str] = []
    current = ""

    for seg in segments:
        if not current:
            current = seg
        elif len(current) + 1 + len(seg) <= chunk_size:
            current = f"{current} {seg}"
        else:
            chunks.append(current)
            # Carry trailing overlap into the next chunk
            if overlap > 0 and len(current) > overlap:
                tail = current[-overlap:]
                space_idx = tail.find(" ")
                carry = tail[space_idx + 1:] if space_idx != -1 else tail
                current = f"{carry} {seg}".strip()
            else:
                current = seg

        # Hard-split an individual segment larger than chunk_size
        while len(current) > chunk_size * 1.4:
            split_at = current.rfind(" ", 0, chunk_size)
            if split_at <= 0:
                split_at = chunk_size
            chunks.append(current[:split_at].strip())
            start = max(0, split_at - overlap)
            current = current[start:].strip()

    if current:
        chunks.append(current)

    return chunks
