from dataclasses import dataclass
import re

import httpx

from app.core.config import Settings, settings
from app.services.pdf_extractor import TextChunk
from app.services.rag_retriever import (
    _cosine_distance_python,
    _is_ollama_online,
    _normalize_text,
    compute_embedding,
    deterministic_hash_embedding,
)
from app.models.rag import EMBEDDING_DIM


@dataclass(slots=True)
class IndexedChunk:
    """PDF chunk paired with its vector embedding and normalized tokens."""

    chunk: TextChunk
    embedding: list[float]
    tokens: set[str]
    embed_model: str


def _tokenize(text: str) -> set[str]:
    return {
        tok
        for tok in re.findall(r"[a-z0-9_]{3,}", _normalize_text(text))
        if tok not in {"para", "como", "com", "que", "uma", "dos", "das", "por", "nao"}
    }


class SummaryVectorIndex:
    """In-memory hybrid vector + lexical index for uploaded study PDFs."""

    def __init__(self, items: list[IndexedChunk], embed_model: str) -> None:
        self.items = items
        self.embed_model = embed_model

    @classmethod
    async def build(
        cls,
        chunks: list[TextChunk],
        cfg: Settings | None = None,
        *,
        batch_size: int = 32,
    ) -> "SummaryVectorIndex":
        active_cfg = cfg or settings
        ollama_online = (
            active_cfg.prefer_local_ollama
            and bool(active_cfg.ollama_base_url)
            and await _is_ollama_online(active_cfg.ollama_base_url)
        )

        indexed: list[IndexedChunk] = []
        if ollama_online and chunks:
            try:
                timeout = httpx.Timeout(45.0, connect=2.0)
                async with httpx.AsyncClient(timeout=timeout) as client:
                    for i in range(0, len(chunks), batch_size):
                        batch = chunks[i : i + batch_size]
                        is_last_batch = (i + batch_size) >= len(chunks)
                        payload: dict[str, object] = {
                            "model": active_cfg.ollama_embed_model,
                            "input": [c.text for c in batch],
                        }
                        if is_last_batch:
                            # Free ~1.2 GB VRAM immediately before loading the 14B chat model
                            payload["keep_alive"] = 0
                        resp = await client.post(
                            f"{active_cfg.ollama_base_url.rstrip('/')}/api/embed",
                            json=payload,
                        )
                        resp.raise_for_status()
                        embeddings = resp.json().get("embeddings") or []
                        if len(embeddings) != len(batch) or len(embeddings[0]) != EMBEDDING_DIM:
                            raise ValueError("Unexpected batch embedding shape from Ollama.")
                        for chunk, vec in zip(batch, embeddings):
                            indexed.append(
                                IndexedChunk(
                                    chunk=chunk,
                                    embedding=[float(x) for x in vec],
                                    tokens=_tokenize(chunk.text),
                                    embed_model=active_cfg.ollama_embed_model,
                                )
                            )
                return cls(items=indexed, embed_model=active_cfg.ollama_embed_model)
            except Exception:
                indexed.clear()

        for chunk in chunks:
            indexed.append(
                IndexedChunk(
                    chunk=chunk,
                    embedding=deterministic_hash_embedding(chunk.text, EMBEDDING_DIM),
                    tokens=_tokenize(chunk.text),
                    embed_model="local-trigram-1024",
                )
            )
        used_model = indexed[0].embed_model if indexed else "none"
        return cls(items=indexed, embed_model=used_model)

    async def retrieve(
        self,
        query: str,
        *,
        top_k: int = 8,
        cfg: Settings | None = None,
    ) -> list[TextChunk]:
        """Return top-K chunks ranked by hybrid semantic cosine + lexical overlap."""
        if not self.items:
            return []

        active_cfg = cfg or settings
        query_vec: list[float] | None = None
        if (
            self.embed_model != "local-trigram-1024"
            and active_cfg.prefer_local_ollama
            and active_cfg.ollama_base_url
            and await _is_ollama_online(active_cfg.ollama_base_url)
        ):
            try:
                timeout = httpx.Timeout(20.0, connect=2.0)
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.post(
                        f"{active_cfg.ollama_base_url.rstrip('/')}/api/embed",
                        json={
                            "model": active_cfg.ollama_embed_model,
                            "input": query,
                            "keep_alive": 0,
                        },
                    )
                    if resp.status_code == 200:
                        embeddings = resp.json().get("embeddings") or []
                        if embeddings and len(embeddings[0]) == EMBEDDING_DIM:
                            query_vec = [float(x) for x in embeddings[0]]
            except Exception:
                query_vec = None

        if query_vec is None:
            query_vec, _ = await compute_embedding(
                query,
                active_cfg,
                ollama_online=False,
            )
        query_tokens = _tokenize(query)

        scored: list[tuple[float, TextChunk]] = []
        for item in self.items:
            cos_sim = 1.0 - _cosine_distance_python(query_vec, item.embedding)
            lexical = (
                len(query_tokens & item.tokens) / max(1, len(query_tokens))
                if query_tokens
                else 0.0
            )
            score = 0.78 * cos_sim + 0.22 * lexical
            scored.append((score, item.chunk))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [chunk for _, chunk in scored[:top_k]]
