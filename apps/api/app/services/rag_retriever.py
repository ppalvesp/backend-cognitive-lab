import hashlib
import json
import math
import re
import unicodedata
from dataclasses import dataclass

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_seeds_dir, settings
from app.models.rag import EMBEDDING_DIM, OfficialDocChunk


@dataclass(slots=True)
class RetrievedDocChunk:
    slug: str
    stack: str
    title: str
    source_name: str
    source_url: str
    content: str
    symbols: list[str]
    score: float
    retrieval_method: str


def _normalize_text(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    without_accents = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", without_accents).strip()


def _cosine_distance_python(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute exact cosine distance (1 - cos_sim) in <1ms over normalized vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 1.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a <= 1e-9 or norm_b <= 1e-9:
        return 1.0
    sim = max(-1.0, min(1.0, dot / (norm_a * norm_b)))
    return 1.0 - sim


def deterministic_hash_embedding(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """
    Fast, zero-dependency L2-normalized feature-hashed embedding (word unigrams +
    character 3-grams) so cosine distance works reliably offline and before bge-m3
    is downloaded in Ollama.
    """
    norm = _normalize_text(text)
    vec = [0.0] * dim
    if not norm:
        vec[0] = 1.0
        return vec

    tokens = re.findall(r"[a-z0-9_#@.>=-]+", norm)
    features: list[tuple[str, float]] = [(f"w:{tok}", 2.0) for tok in tokens]
    compact = norm.replace(" ", "_")
    for i in range(max(0, len(compact) - 2)):
        features.append((f"g:{compact[i : i + 3]}", 0.7))

    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        h = int.from_bytes(digest, "little")
        bucket = h % dim
        sign = 1.0 if ((h >> 32) & 1) == 0 else -1.0
        vec[bucket] += sign * weight

    magnitude = math.sqrt(sum(v * v for v in vec))
    if magnitude <= 1e-9:
        vec[0] = 1.0
        return vec
    return [round(v / magnitude, 6) for v in vec]


async def _is_ollama_online(base_url: str, required_model: str | None = None) -> bool:
    try:
        timeout = httpx.Timeout(2.0, connect=0.25)
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.get(f"{base_url.rstrip('/')}/api/tags")
            if r.status_code != 200:
                return False
            if not required_model:
                return True
            target = required_model.strip().lower()
            models = [
                str(m.get("name", "")).lower()
                for m in (r.json().get("models") or [])
                if isinstance(m, dict)
            ]
            return any(m == target or m.startswith(f"{target}:") for m in models)
    except Exception:
        return False


async def compute_embedding(
    text: str,
    cfg: Settings | None = None,
    *,
    ollama_online: bool | None = None,
) -> tuple[list[float], str]:
    """
    Attempts to compute a 1024-dim vector via local Ollama (bge-m3).
    Falls back cleanly to deterministic_hash_embedding(1024) if Ollama is offline
    or returns a different dimension.
    """
    active_cfg = cfg or settings
    if active_cfg.prefer_local_ollama and active_cfg.ollama_base_url:
        reachable = (
            ollama_online
            if ollama_online is not None
            else await _is_ollama_online(
                active_cfg.ollama_base_url, active_cfg.ollama_embed_model
            )
        )
        if reachable:
            try:
                timeout = httpx.Timeout(5.0, connect=0.25)
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.post(
                        f"{active_cfg.ollama_base_url.rstrip('/')}/api/embed",
                        json={
                            "model": active_cfg.ollama_embed_model,
                            "input": text,
                        },
                    )
                    if resp.status_code == 200:
                        payload = resp.json()
                        embeddings = payload.get("embeddings") or []
                        if (
                            embeddings
                            and isinstance(embeddings[0], list)
                            and len(embeddings[0]) == EMBEDDING_DIM
                        ):
                            return (
                                [float(x) for x in embeddings[0]],
                                active_cfg.ollama_embed_model,
                            )
            except Exception:
                pass

    return deterministic_hash_embedding(text, EMBEDDING_DIM), "local-trigram-1024"


_DOC_NODE_GATE_CACHE: tuple[float, dict[str, str]] | None = None


def _get_doc_introduced_slug_map() -> dict[str, str]:
    """Return mapping of doc_chunk.slug -> introduced_in_slug from official_docs_seed.json."""
    global _DOC_NODE_GATE_CACHE
    docs_seed_path = get_seeds_dir() / "official_docs_seed.json"
    try:
        mtime = docs_seed_path.stat().st_mtime
    except OSError:
        return {}
    if _DOC_NODE_GATE_CACHE is not None and _DOC_NODE_GATE_CACHE[0] == mtime:
        return _DOC_NODE_GATE_CACHE[1]
    raw_items: list[dict[str, object]] = json.loads(
        docs_seed_path.read_text(encoding="utf-8")
    )
    mapping = {
        str(item["slug"]): str(item["introduced_in_slug"]).strip()
        for item in raw_items
        if item.get("slug") and item.get("introduced_in_slug")
    }
    _DOC_NODE_GATE_CACHE = (mtime, mapping)
    return mapping


async def ensure_official_docs_seeded(
    session: AsyncSession,
    force_reembed: bool = False,
) -> int:
    """Idempotently upserts official_docs_seed.json into official_doc_chunks."""
    docs_seed_path = get_seeds_dir() / "official_docs_seed.json"
    raw_items: list[dict[str, object]] = json.loads(
        docs_seed_path.read_text(encoding="utf-8")
    )
    existing_rows = list(
        (await session.execute(select(OfficialDocChunk))).scalars().all()
    )
    by_slug = {row.slug: row for row in existing_rows}

    needs_sync = force_reembed or len(by_slug) < len(raw_items)
    if not needs_sync:
        for item in raw_items:
            row = by_slug.get(str(item["slug"]))
            if (
                row is None
                or row.min_phase != int(item.get("min_phase", 0))  # type: ignore[call-overload]
                or row.title != str(item["title"])
                or row.content != str(item["content"])
            ):
                needs_sync = True
                break

    if not needs_sync:
        return len(by_slug)

    ollama_up = (
        await _is_ollama_online(settings.ollama_base_url, settings.ollama_embed_model)
        if settings.prefer_local_ollama and settings.ollama_base_url
        else False
    )

    prepared: list[tuple[dict[str, object], list[str], list[str], str]] = []
    for item in raw_items:
        symbols = [str(s) for s in (item.get("symbols") or [])]  # type: ignore[union-attr]
        keywords = [str(k) for k in (item.get("keywords") or [])]  # type: ignore[union-attr]
        embed_input = (
            f"{item['title']}\nSymbols: {', '.join(symbols)}\n"
            f"Keywords: {', '.join(keywords)}\n{item['content']}"
        )
        prepared.append((item, symbols, keywords, embed_input))

    batch_vectors: list[tuple[list[float], str]] | None = None
    if ollama_up and prepared:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=0.5)) as client:
                resp = await client.post(
                    f"{settings.ollama_base_url.rstrip('/')}/api/embed",
                    json={
                        "model": settings.ollama_embed_model,
                        "input": [p[3] for p in prepared],
                    },
                )
                if resp.status_code == 200:
                    raw_embs = resp.json().get("embeddings") or []
                    if (
                        len(raw_embs) == len(prepared)
                        and all(isinstance(v, list) and len(v) == EMBEDDING_DIM for v in raw_embs)
                    ):
                        batch_vectors = [
                            ([float(x) for x in v], settings.ollama_embed_model)
                            for v in raw_embs
                        ]
        except Exception:
            batch_vectors = None

    for idx, (item, symbols, keywords, embed_input) in enumerate(prepared):
        slug = str(item["slug"])
        title = str(item["title"])
        content = str(item["content"])
        if batch_vectors is not None:
            vec, model_name = batch_vectors[idx]
        else:
            vec, model_name = deterministic_hash_embedding(embed_input, EMBEDDING_DIM), "local-trigram-1024"

        existing = by_slug.get(slug)
        if existing is None:
            session.add(
                OfficialDocChunk(
                    slug=slug,
                    stack=str(item["stack"]),
                    title=title,
                    source_name=str(item["source_name"]),
                    source_url=str(item["source_url"]),
                    min_phase=int(item.get("min_phase", 0)),  # type: ignore[call-overload]
                    symbols=symbols,
                    keywords=keywords,
                    content=content,
                    embedding_model=model_name,
                    embedding=vec,
                )
            )
        else:
            existing.stack = str(item["stack"])
            existing.title = title
            existing.source_name = str(item["source_name"])
            existing.source_url = str(item["source_url"])
            existing.min_phase = int(item.get("min_phase", 0))  # type: ignore[call-overload]
            existing.symbols = symbols
            existing.keywords = keywords
            existing.content = content
            existing.embedding_model = model_name
            existing.embedding = vec

    await session.commit()
    return len(raw_items)


async def hybrid_retrieve_docs(
    session: AsyncSession,
    *,
    query: str,
    focus_term: str | None = None,
    stack_filter: str | None = None,
    max_phase: int | None = None,
    allowed_node_slugs: set[str] | None = None,
    top_k: int = 3,
) -> list[RetrievedDocChunk]:
    """
    Hybrid RAG over Embedded SQLite or PostgreSQL pgvector:
    Combines vector cosine similarity with exact symbol/token matching and
    bilingual keyword overlap so focused questions never miss their exact
    official documentation chunk.
    """
    await ensure_official_docs_seeded(session)

    combined_query = f"{focus_term or ''} {query}".strip()
    query_vec, vec_model = await compute_embedding(combined_query)

    sample_model = (
        await session.execute(select(OfficialDocChunk.embedding_model).limit(1))
    ).scalar_one_or_none()
    if sample_model == "local-trigram-1024" and vec_model != "local-trigram-1024":
        query_vec = deterministic_hash_embedding(combined_query, EMBEDDING_DIM)
        vec_model = "local-trigram-1024"

    dialect_name = session.get_bind().dialect.name
    rows_with_distance: list[tuple[OfficialDocChunk, float]] = []

    if dialect_name == "postgresql":
        distance_col = OfficialDocChunk.embedding.cosine_distance(  # type: ignore[attr-defined]
            query_vec
        ).label("distance")
        stmt = select(OfficialDocChunk, distance_col)
        if stack_filter:
            stmt = stmt.where(
                OfficialDocChunk.stack == stack_filter.lower().strip()
            )
        stmt = stmt.order_by(distance_col.asc())
        pg_rows = (await session.execute(stmt)).all()
        rows_with_distance = [
            (chunk, float(dist if dist is not None else 1.0))
            for chunk, dist in pg_rows
        ]
    else:
        sqlite_stmt = select(OfficialDocChunk)
        if stack_filter:
            sqlite_stmt = sqlite_stmt.where(
                OfficialDocChunk.stack == stack_filter.lower().strip()
            )
        chunks = list((await session.execute(sqlite_stmt)).scalars().all())
        rows_with_distance = [
            (chunk, _cosine_distance_python(chunk.embedding, query_vec))
            for chunk in chunks
        ]
        rows_with_distance.sort(key=lambda pair: pair[1])

    if not rows_with_distance:
        return []

    norm_query = _normalize_text(query)
    query_words = set(re.findall(r"[a-z0-9_#@.>=-]{2,}", norm_query))
    norm_focus = _normalize_text(focus_term or "")
    doc_gate_map = _get_doc_introduced_slug_map()

    scored: list[RetrievedDocChunk] = []
    vec_backend = "pgvector" if dialect_name == "postgresql" else "sqlite-vec"
    for chunk, dist in rows_with_distance:
        required_slug = doc_gate_map.get(chunk.slug)
        if allowed_node_slugs is not None:
            if required_slug and required_slug not in allowed_node_slugs:
                continue
            if max_phase is not None and chunk.min_phase > max_phase:
                continue
        elif max_phase is not None and chunk.min_phase > max_phase:
            continue

        vector_sim = max(0.0, 1.0 - dist)

        symbol_boost = 0.0
        for sym in chunk.symbols:
            norm_sym = _normalize_text(sym)
            if not norm_sym:
                continue
            if norm_focus and (
                norm_focus == norm_sym
                or norm_sym in norm_focus
                or norm_focus in norm_sym
            ):
                symbol_boost = max(symbol_boost, 0.55)
            elif norm_sym in norm_query:
                symbol_boost = max(symbol_boost, 0.35)

        kw_hits = 0
        for kw in chunk.keywords:
            norm_kw = _normalize_text(kw)
            if norm_kw and (norm_kw in norm_query or norm_kw in query_words):
                kw_hits += 1
        keyword_boost = min(0.30, kw_hits * 0.09)

        phase_bonus = (
            0.06
            if (max_phase is not None and chunk.min_phase <= max_phase)
            else 0.0
        )

        final_score = round(
            vector_sim * 0.55 + symbol_boost + keyword_boost + phase_bonus, 4
        )
        method = (
            f"{vec_backend}({vec_model})+symbol"
            if symbol_boost > 0
            else f"{vec_backend}({vec_model})+hybrid"
        )
        scored.append(
            RetrievedDocChunk(
                slug=chunk.slug,
                stack=chunk.stack,
                title=chunk.title,
                source_name=chunk.source_name,
                source_url=chunk.source_url,
                content=chunk.content,
                symbols=list(chunk.symbols),
                score=final_score,
                retrieval_method=method,
            )
        )

    scored.sort(key=lambda item: item.score, reverse=True)
    return scored[: max(1, top_k)]
