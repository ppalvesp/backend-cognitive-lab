from dataclasses import dataclass
from functools import lru_cache
import json
import math
import re
from typing import Any

import httpx

from app.core.config import Settings, get_seeds_dir, settings
from app.models.rag import EMBEDDING_DIM
from app.services.pdf_extractor import ExtractedPdfBundle, PdfPageText, TextChunk
from app.services.rag_retriever import (
    _cosine_distance_python,
    _is_ollama_online,
    _normalize_text,
    compute_embedding,
    deterministic_hash_embedding,
)

STOPWORDS_PT: frozenset[str] = frozenset(
    {
        "para", "como", "com", "que", "uma", "uns", "umas", "dos", "das", "por", "nao",
        "mais", "menos", "muito", "pode", "podem", "entre", "sobre", "quando", "onde",
        "qual", "quais", "pelo", "pela", "pelos", "pelas", "este", "esta", "esse", "essa",
        "isso", "isto", "sao", "foi", "ser", "tem", "nos", "nas", "aos",
    }
)


@dataclass(slots=True)
class IndexedChunk:
    """PDF chunk paired with its vector embedding, token frequencies, and normalized token set."""

    chunk: TextChunk
    embedding: list[float]
    tokens: set[str]
    term_freqs: dict[str, int]
    doc_len: int
    embed_model: str


def _tokenize_list(text: str) -> list[str]:
    return [
        tok
        for tok in re.findall(r"[a-z0-9_]{2,}", _normalize_text(text))
        if len(tok) >= 3 and tok not in STOPWORDS_PT
    ]


def _tokenize(text: str) -> set[str]:
    return set(_tokenize_list(text))


class SummaryVectorIndex:
    """In-memory hybrid vector + BM25 lexical + MMR diversified index for study documents."""

    def __init__(self, items: list[IndexedChunk], embed_model: str) -> None:
        self.items = items
        self.embed_model = embed_model
        self.num_docs = len(items)
        self.avg_dl = (
            sum(it.doc_len for it in items) / max(1, len(items))
            if items
            else 1.0
        )
        # Precompute BM25 inverse document frequencies (IDF)
        df: dict[str, int] = {}
        for it in items:
            for tok in it.tokens:
                df[tok] = df.get(tok, 0) + 1
        self.idf: dict[str, float] = {
            tok: math.log(1.0 + (self.num_docs - freq + 0.5) / (freq + 0.5))
            for tok, freq in df.items()
        }

    @classmethod
    async def build(
        cls,
        chunks: list[TextChunk],
        cfg: Settings | None = None,
        *,
        batch_size: int = 32,
        provider: str = "openrouter",
    ) -> "SummaryVectorIndex":
        active_cfg = cfg or settings

        def _make_tf(text: str) -> tuple[set[str], dict[str, int], int]:
            tok_list = _tokenize_list(text)
            tf: dict[str, int] = {}
            for t in tok_list:
                tf[t] = tf.get(t, 0) + 1
            return set(tf.keys()), tf, max(1, len(tok_list))

        # 1. Try local Ollama bge-m3 embeddings first if online and fast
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
                            toks, tf, dl = _make_tf(chunk.text)
                            indexed.append(
                                IndexedChunk(
                                    chunk=chunk,
                                    embedding=[float(x) for x in vec],
                                    tokens=toks,
                                    term_freqs=tf,
                                    doc_len=dl,
                                    embed_model=active_cfg.ollama_embed_model,
                                )
                            )
                return cls(items=indexed, embed_model=active_cfg.ollama_embed_model)
            except Exception:
                indexed.clear()

        # 2. Deterministic trigram-1024 + BM25 hybrid (instant, zero-latency, offline-safe)
        for chunk in chunks:
            toks, tf, dl = _make_tf(chunk.text)
            indexed.append(
                IndexedChunk(
                    chunk=chunk,
                    embedding=deterministic_hash_embedding(chunk.text, EMBEDDING_DIM),
                    tokens=toks,
                    term_freqs=tf,
                    doc_len=dl,
                    embed_model="hybrid-bm25-trigram-1024",
                )
            )
        used_model = indexed[0].embed_model if indexed else "none"
        return cls(items=indexed, embed_model=used_model)

    def _bm25_score(self, query_tokens: set[str], item: IndexedChunk, *, k1: float = 1.5, b: float = 0.75) -> float:
        if not query_tokens:
            return 0.0
        score = 0.0
        norm_dl = item.doc_len / max(1.0, self.avg_dl)
        for tok in query_tokens:
            tf = item.term_freqs.get(tok, 0)
            if tf <= 0:
                continue
            idf = self.idf.get(tok, 0.5)
            denom = tf + k1 * (1.0 - b + b * norm_dl)
            score += idf * ((tf * (k1 + 1.0)) / max(1e-6, denom))
        # Normalize roughly into [0, 1] range for fusion
        max_possible = sum(self.idf.get(t, 1.0) for t in query_tokens) or 1.0
        return min(1.0, score / max_possible)

    async def retrieve(
        self,
        query: str,
        *,
        top_k: int = 8,
        cfg: Settings | None = None,
        allowed_filenames: set[str] | None = None,
        exclude_filenames: set[str] | None = None,
        diversify_mmr: bool = True,
    ) -> list[TextChunk]:
        """Return top-K chunks ranked by hybrid semantic cosine + BM25 + optional MMR diversity."""
        if not self.items:
            return []

        active_cfg = cfg or settings
        query_vec: list[float] | None = None
        if (
            not self.embed_model.startswith("hybrid-")
            and self.embed_model != "local-trigram-1024"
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

        candidates: list[tuple[float, IndexedChunk]] = []
        for item in self.items:
            fname = item.chunk.filename
            if allowed_filenames is not None and fname not in allowed_filenames:
                continue
            if exclude_filenames is not None and fname in exclude_filenames:
                continue

            cos_sim = max(0.0, 1.0 - _cosine_distance_python(query_vec, item.embedding))
            bm25 = self._bm25_score(query_tokens, item)
            lexical_overlap = (
                len(query_tokens & item.tokens) / max(1, len(query_tokens))
                if query_tokens
                else 0.0
            )
            score = 0.55 * cos_sim + 0.30 * bm25 + 0.15 * lexical_overlap
            candidates.append((score, item))

        candidates.sort(key=lambda pair: pair[0], reverse=True)
        if not diversify_mmr or len(candidates) <= top_k:
            return [it.chunk for _, it in candidates[:top_k]]

        # Maximal Marginal Relevance (MMR) over top 3*top_k pool so we cover multiple pages/subtopics
        pool = candidates[: max(top_k * 3, 18)]
        selected: list[IndexedChunk] = []
        lambda_mult = 0.78
        while pool and len(selected) < top_k:
            if not selected:
                _, first = pool.pop(0)
                selected.append(first)
                continue
            best_idx = 0
            best_mmr = -1e9
            for idx, (rel_score, cand) in enumerate(pool):
                max_sim_to_selected = max(
                    (
                        len(cand.tokens & sel.tokens) / max(1, len(cand.tokens | sel.tokens))
                        for sel in selected
                    ),
                    default=0.0,
                )
                mmr = lambda_mult * rel_score - (1.0 - lambda_mult) * max_sim_to_selected
                if mmr > best_mmr:
                    best_mmr = mmr
                    best_idx = idx
            _, chosen = pool.pop(best_idx)
            selected.append(chosen)

        return [it.chunk for it in selected]


def build_ordered_file_pages_context(
    bundle: ExtractedPdfBundle,
    filenames: list[str],
    *,
    max_chars: int = 38000,
) -> str:
    """
    Build complete sequential page-by-page context for the primary lecture file(s) of a section.
    This guarantees OpenRouter sees EVERY slide, table, and formula in order (just like Carbon Medium).
    """
    target_set = set(filenames)
    matching_pages: list[PdfPageText] = [
        p for p in bundle.pages if p.filename in target_set and p.text.strip()
    ]
    if not matching_pages:
        return ""

    parts: list[str] = []
    total = 0
    for p in matching_pages:
        block = f"=== [{p.filename} · Slide/Página {p.page_number}] ===\n{p.text}"
        if total + len(block) > max_chars:
            remaining = max(0, max_chars - total)
            if remaining > 250:
                parts.append(block[:remaining] + "\n[...]")
            break
        parts.append(block)
        total += len(block) + 2
    return "\n\n".join(parts)


@lru_cache(maxsize=1)
def load_carbon_gold_seed() -> dict[str, Any]:
    """Load bundled Carbon Medium gold-standard playbook & few-shot exemplars."""
    seed_path = get_seeds_dir() / "carbon_gold_exemplars.json"
    if not seed_path.exists():
        return {"playbook_rules": {}, "exemplars": []}
    try:
        return json.loads(seed_path.read_text(encoding="utf-8"))
    except Exception:
        return {"playbook_rules": {}, "exemplars": []}


def get_carbon_playbook_rules() -> dict[str, str]:
    """Return the core Carbon Medium pedagogical, anti-spoiler, and honesty rules."""
    data = load_carbon_gold_seed()
    rules = data.get("playbook_rules")
    return rules if isinstance(rules, dict) else {}


def retrieve_gold_exemplars(
    query: str,
    *,
    stage: str | None = None,
    top_k: int = 2,
) -> list[dict[str, Any]]:
    """
    Retrieve the closest Carbon Medium gold-standard exemplars by hybrid cosine + tag/token overlap.
    Used both internally by the OpenRouter generator and via MCP tool calls.
    """
    data = load_carbon_gold_seed()
    exemplars = [e for e in (data.get("exemplars") or []) if isinstance(e, dict)]
    if stage:
        exemplars = [e for e in exemplars if e.get("stage") == stage]
    if not exemplars:
        return []

    q_vec = deterministic_hash_embedding(query or stage or "medicina", EMBEDDING_DIM)
    q_tokens = _tokenize(query)

    scored: list[tuple[float, dict[str, Any]]] = []
    for ex in exemplars:
        blob = " ".join(
            [
                str(ex.get("title") or ""),
                " ".join(str(t) for t in (ex.get("tags") or [])),
                str(ex.get("content") or ""),
            ]
        )
        ex_vec = deterministic_hash_embedding(blob, EMBEDDING_DIM)
        ex_tokens = _tokenize(blob)
        cos_sim = max(0.0, 1.0 - _cosine_distance_python(q_vec, ex_vec))
        lex = len(q_tokens & ex_tokens) / max(1, len(q_tokens)) if q_tokens else 0.0
        scored.append((0.65 * cos_sim + 0.35 * lex, ex))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [ex for _, ex in scored[:top_k]]
