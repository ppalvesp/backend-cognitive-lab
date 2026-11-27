from datetime import UTC, datetime, timedelta
import math

from app.services.fsrs_engine import (
    FSRSCardInput,
    FSRSEngine,
    evaluate_calibration,
)
from app.services.interleaving import (
    InterleaveCandidate,
    has_no_adjacent_duplicate_nodes,
    interleave_candidates,
)


def test_fsrs_forgetting_curve_retrievability_and_optimal_interval() -> None:
    engine = FSRSEngine(request_retention=0.90)
    stability = 10.0

    # At t = 0 days, retrievability is 1.0; at t = S days, retrievability is 0.90
    assert engine.compute_retrievability(stability, 0.0) == 1.0
    assert math.isclose(
        engine.compute_retrievability(stability, stability), 0.90, rel_tol=1e-5
    )
    assert engine.compute_retrievability(stability, 30.0) < 0.90
    assert math.isclose(
        engine.optimal_interval_days(stability), stability, rel_tol=1e-5
    )


def test_fsrs_new_card_ratings_are_strictly_monotonic() -> None:
    engine = FSRSEngine()
    now = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
    new_card = FSRSCardInput()

    r_again = engine.schedule_review(new_card, rating=1, now=now)
    r_hard = engine.schedule_review(new_card, rating=2, now=now)
    r_good = engine.schedule_review(new_card, rating=3, now=now)
    r_easy = engine.schedule_review(new_card, rating=4, now=now)

    assert (
        r_again.due_date < r_hard.due_date < r_good.due_date < r_easy.due_date
    )
    assert (
        r_again.stability
        < r_hard.stability
        < r_good.stability
        < r_easy.stability
    )
    assert (
        r_again.difficulty
        > r_hard.difficulty
        > r_good.difficulty
        > r_easy.difficulty
    )
    assert r_again.state == "learning"
    assert r_good.state == "review"
    assert r_easy.state == "review"


def test_fsrs_spaced_reviews_expand_stability_and_lapse_triggers_relearning() -> None:
    engine = FSRSEngine()
    t0 = datetime(2026, 11, 25, 8, 0, tzinfo=UTC)

    first = engine.schedule_review(FSRSCardInput(), rating=3, now=t0)
    card_after_first = FSRSCardInput(
        stability=first.stability,
        difficulty=first.difficulty,
        lapses=first.lapses,
        state=first.state,
        due_date=first.due_date,
        last_reviewed_at=first.last_reviewed_at,
    )

    # Review on due_date with rating=3 (Good) -> stability expands significantly
    t1 = first.due_date
    second = engine.schedule_review(card_after_first, rating=3, now=t1)
    assert second.state == "review"
    assert second.stability > first.stability * 2.0
    assert second.lapses == 0

    # Subsequent lapse (rating=1 / Again) -> stability drops, lapses increments, relearning
    card_after_second = FSRSCardInput(
        stability=second.stability,
        difficulty=second.difficulty,
        lapses=second.lapses,
        state=second.state,
        due_date=second.due_date,
        last_reviewed_at=second.last_reviewed_at,
    )
    t2 = second.due_date
    lapsed = engine.schedule_review(card_after_second, rating=1, now=t2)
    assert lapsed.state == "relearning"
    assert lapsed.lapses == 1
    assert lapsed.stability < second.stability
    assert lapsed.due_date == t2 + timedelta(minutes=10)


def test_metacognitive_calibration_penalizes_illusion_of_competence() -> None:
    engine = FSRSEngine()
    now = datetime(2026, 11, 25, 10, 0, tzinfo=UTC)
    review_card = FSRSCardInput(
        stability=8.5,
        difficulty=5.0,
        lapses=0,
        state="review",
        due_date=now,
        last_reviewed_at=now - timedelta(days=8.5),
    )

    calibrated_miss = engine.schedule_review(
        review_card, rating=1, confidence_level="low", now=now
    )
    overconfident_miss = engine.schedule_review(
        review_card, rating=1, confidence_level="high", now=now
    )

    assert calibrated_miss.calibration.status == "well_calibrated"
    assert calibrated_miss.calibration.illusion_of_competence is False

    assert overconfident_miss.calibration.status == "illusion_of_competence"
    assert overconfident_miss.calibration.illusion_of_competence is True
    assert overconfident_miss.calibration.priority_boosted is True
    assert overconfident_miss.due_date < calibrated_miss.due_date
    assert overconfident_miss.stability < calibrated_miss.stability
    assert overconfident_miss.difficulty > calibrated_miss.difficulty

    underconfident = evaluate_calibration(
        confidence_level="low", is_correct=True, rating=4
    )
    assert underconfident.status == "underconfident"


def test_interleaving_prevents_same_node_blocks_and_surfaces_illusion_first() -> None:
    raw = [
        # 4 items from internet-basics
        InterleaveCandidate("ib-1", "internet-basics", 35.0, False, "ib-1"),
        InterleaveCandidate("ib-2", "internet-basics", 32.0, False, "ib-2"),
        InterleaveCandidate("ib-3", "internet-basics", 28.0, False, "ib-3"),
        InterleaveCandidate("ib-4", "internet-basics", 20.0, False, "ib-4"),
        # 3 items from http-https
        InterleaveCandidate("http-1", "http-https", 40.0, False, "http-1"),
        InterleaveCandidate("http-2", "http-https", 30.0, False, "http-2"),
        InterleaveCandidate("http-3", "http-https", 18.0, False, "http-3"),
        # 2 items from dns-and-hosting, one with an illusion_of_competence alert
        InterleaveCandidate(
            "dns-alert", "dns-and-hosting", 142.0, True, "dns-alert"
        ),
        InterleaveCandidate("dns-2", "dns-and-hosting", 22.0, False, "dns-2"),
    ]

    ordered = interleave_candidates(raw)
    assert len(ordered) == 9
    slugs = [item.node_slug for item in ordered]

    # Since max bucket size is 4 <= ceil(9 / 2) = 5, zero adjacent duplicates must occur
    assert has_no_adjacent_duplicate_nodes(slugs) is True
    # Illusion-of-competence item leads the session immediately
    assert ordered[0].item_id == "dns-alert"
