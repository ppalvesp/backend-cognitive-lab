from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Generic, TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class InterleaveCandidate(Generic[T]):
    """Topic-tagged review item ready for anti-clustered scheduling."""

    item_id: str
    node_slug: str
    urgency_score: float
    has_illusion_alert: bool
    payload: T


def compute_review_urgency(
    *,
    retrievability: float,
    difficulty: float,
    due_date: datetime,
    now: datetime,
    has_illusion_alert: bool = False,
) -> float:
    """Calculate review priority combining memory decay, difficulty, and calibration."""
    due_utc = (
        due_date if due_date.tzinfo is not None else due_date.replace(tzinfo=UTC)
    )
    now_utc = now if now.tzinfo is not None else now.replace(tzinfo=UTC)
    overdue_hours = max(0.0, (now_utc - due_utc).total_seconds() / 3600.0)

    illusion_boost = 100.0 if has_illusion_alert else 0.0
    forgetting_weight = (1.0 - min(1.0, max(0.0, retrievability))) * 50.0
    difficulty_weight = min(10.0, max(0.0, difficulty)) * 2.0
    overdue_weight = min(48.0, overdue_hours * 0.5)

    return round(
        illusion_boost + forgetting_weight + difficulty_weight + overdue_weight,
        4,
    )


def interleave_candidates(
    candidates: Sequence[InterleaveCandidate[T]],
    limit: int | None = None,
) -> list[InterleaveCandidate[T]]:
    """
    Order review items mixing distinct roadmap nodes (Rohrer & Taylor, 2007).

    Uses greedy Max-Remaining Non-Adjacent bucket selection so consecutive cards
    from the same roadmap node are avoided whenever mathematically possible, while
    surfacing high-urgency / illusion-of-competence items early.
    """
    if not candidates:
        return []

    target_len = (
        len(candidates) if limit is None else min(max(0, limit), len(candidates))
    )
    if target_len == 0:
        return []

    # Sort globally first so per-node queues preserve internal urgency order
    sorted_items = sorted(
        candidates,
        key=lambda c: (-int(c.has_illusion_alert), -c.urgency_score, c.item_id),
    )

    buckets: dict[str, deque[InterleaveCandidate[T]]] = {}
    for item in sorted_items:
        buckets.setdefault(item.node_slug, deque()).append(item)

    interleaved: list[InterleaveCandidate[T]] = []
    previous_slug: str | None = None

    while len(interleaved) < target_len and buckets:
        non_adjacent_slugs = [
            slug for slug in buckets if slug != previous_slug
        ]
        candidate_slugs = (
            non_adjacent_slugs if non_adjacent_slugs else list(buckets.keys())
        )

        # On the very first card, prioritize any bucket holding an illusion-of-competence alert
        # unless another bucket strictly dominates more than half of remaining items.
        remaining_total = sum(len(q) for q in buckets.values())

        def bucket_priority(slug: str) -> tuple[int, int, float, str]:
            queue = buckets[slug]
            head = queue[0]
            must_drain_first = 1 if len(queue) > (remaining_total // 2) else 0
            lead_illusion = (
                1
                if (previous_slug is None and head.has_illusion_alert)
                else 0
            )
            return (
                must_drain_first,
                lead_illusion if must_drain_first == 0 else 0,
                len(queue) + (head.urgency_score / 10000.0),
                slug,
            )

        chosen_slug = max(candidate_slugs, key=bucket_priority)
        chosen_item = buckets[chosen_slug].popleft()
        if not buckets[chosen_slug]:
            del buckets[chosen_slug]

        interleaved.append(chosen_item)
        previous_slug = chosen_slug

    return interleaved


def has_no_adjacent_duplicate_nodes(slugs: Sequence[str]) -> bool:
    """Return True if no two consecutive items belong to the same roadmap node."""
    return all(slugs[i] != slugs[i + 1] for i in range(len(slugs) - 1))
