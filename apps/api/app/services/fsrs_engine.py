from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import math
from typing import Literal

FSRSRating = Literal[1, 2, 3, 4]
CardStateName = Literal["new", "learning", "review", "relearning"]
ConfidenceLevel = Literal["low", "medium", "high"]
CalibrationStatus = Literal[
    "well_calibrated", "illusion_of_competence", "underconfident"
]

# Official FSRS v5 default weights (w0 .. w18)
DEFAULT_FSRS_V5_WEIGHTS: tuple[float, ...] = (
    0.40255,
    1.18385,
    3.173,
    15.69105,
    7.1949,
    0.5345,
    1.4604,
    0.0046,
    1.54575,
    0.1192,
    1.01925,
    1.9395,
    0.11,
    0.29605,
    2.2698,
    0.2315,
    2.9898,
    0.51655,
    0.6621,
)

FSRS_DECAY: float = -0.5
FSRS_FACTOR: float = 19.0 / 81.0


@dataclass(frozen=True)
class FSRSCardInput:
    stability: float = 0.0
    difficulty: float = 0.0
    lapses: int = 0
    state: CardStateName = "new"
    due_date: datetime | None = None
    last_reviewed_at: datetime | None = None


@dataclass(frozen=True)
class CalibrationReport:
    status: CalibrationStatus
    illusion_of_competence: bool
    priority_boosted: bool
    confidence_level: ConfidenceLevel
    is_correct: bool
    message: str


@dataclass(frozen=True)
class FSRSScheduleResult:
    stability: float
    difficulty: float
    due_date: datetime
    interval_days: float
    retrievability_before: float
    lapses: int
    state: CardStateName
    last_reviewed_at: datetime
    calibration: CalibrationReport


def evaluate_calibration(
    confidence_level: ConfidenceLevel,
    is_correct: bool,
    rating: FSRSRating | None = None,
) -> CalibrationReport:
    """Detect metacognitive miscalibration, especially high-confidence errors."""
    effective_correct = is_correct and (rating is None or rating >= 2)

    if not effective_correct and confidence_level == "high":
        return CalibrationReport(
            status="illusion_of_competence",
            illusion_of_competence=True,
            priority_boosted=True,
            confidence_level=confidence_level,
            is_correct=False,
            message=(
                "Alerta de Ilusão de Competência: você marcou confiança alta, "
                "mas errou a recuperação. A estabilidade foi reduzida e o item "
                "recebeu prioridade máxima na fila de revisão."
            ),
        )

    if (
        effective_correct
        and confidence_level == "low"
        and (rating is None or rating >= 3)
    ):
        return CalibrationReport(
            status="underconfident",
            illusion_of_competence=False,
            priority_boosted=False,
            confidence_level=confidence_level,
            is_correct=True,
            message=(
                "Subconfiança detectada: seu domínio real superou sua "
                "estimativa inicial."
            ),
        )

    return CalibrationReport(
        status="well_calibrated",
        illusion_of_competence=False,
        priority_boosted=False,
        confidence_level=confidence_level,
        is_correct=effective_correct,
        message="Julgamento metacognitivo alinhado ao desempenho observado.",
    )


def score_to_fsrs_rating(is_correct: bool, score: float) -> FSRSRating:
    """Map an objective exercise score (0.0..1.0) to an FSRS rating (1..4)."""
    if not is_correct:
        return 1
    if score >= 0.95:
        return 4
    if score >= 0.78:
        return 3
    return 2


class FSRSEngine:
    """Faithful implementation of the FSRS v5 spaced repetition scheduler."""

    def __init__(
        self,
        weights: tuple[float, ...] = DEFAULT_FSRS_V5_WEIGHTS,
        request_retention: float = 0.90,
        maximum_interval_days: float = 3650.0,
    ) -> None:
        if len(weights) != 19:
            raise ValueError("FSRS v5 requires exactly 19 weight parameters.")
        if not (0.70 <= request_retention <= 0.99):
            raise ValueError("request_retention must be between 0.70 and 0.99.")
        self.w = weights
        self.request_retention = request_retention
        self.maximum_interval_days = maximum_interval_days

    @staticmethod
    def _clamp_difficulty(value: float) -> float:
        return round(min(10.0, max(1.0, value)), 4)

    @staticmethod
    def compute_retrievability(stability: float, elapsed_days: float) -> float:
        """Compute power-law memory retrievability R(t, S) in [0.0, 1.0]."""
        if stability <= 0.0:
            return 0.0
        t = max(0.0, elapsed_days)
        retrievability = (1.0 + FSRS_FACTOR * (t / stability)) ** FSRS_DECAY
        return round(min(1.0, max(0.0, retrievability)), 6)

    def optimal_interval_days(self, stability: float) -> float:
        """Compute optimal review interval I(S, r_d) in days for desired retention."""
        if stability <= 0.0:
            return 0.01
        raw = (stability / FSRS_FACTOR) * (
            (self.request_retention ** (1.0 / FSRS_DECAY)) - 1.0
        )
        return min(self.maximum_interval_days, max(0.01, raw))

    def _init_stability(self, rating: FSRSRating) -> float:
        return max(0.1, self.w[rating - 1])

    def _init_difficulty(self, rating: FSRSRating) -> float:
        raw = self.w[4] - math.exp(self.w[5] * (rating - 1)) + 1.0
        return self._clamp_difficulty(raw)

    def _next_difficulty(self, difficulty: float, rating: FSRSRating) -> float:
        delta_d = -self.w[6] * (rating - 3)
        damped = difficulty + delta_d * ((10.0 - difficulty) / 9.0)
        mean_reverted = (
            self.w[7] * self._init_difficulty(4) + (1.0 - self.w[7]) * damped
        )
        return self._clamp_difficulty(mean_reverted)

    def _next_short_term_stability(
        self, stability: float, rating: FSRSRating
    ) -> float:
        scaled = stability * math.exp(
            self.w[17] * (rating - 3 + self.w[18])
        )
        return max(0.1, scaled)

    def _next_recall_stability(
        self,
        difficulty: float,
        stability: float,
        retrievability: float,
        rating: FSRSRating,
    ) -> float:
        hard_penalty = self.w[15] if rating == 2 else 1.0
        easy_bonus = self.w[16] if rating == 4 else 1.0
        inc = (
            math.exp(self.w[8])
            * (11.0 - difficulty)
            * (stability ** (-self.w[9]))
            * (math.exp(self.w[10] * (1.0 - retrievability)) - 1.0)
            * hard_penalty
            * easy_bonus
        )
        return min(self.maximum_interval_days, max(0.1, stability * (1.0 + inc)))

    def _next_forget_stability(
        self, difficulty: float, stability: float, retrievability: float
    ) -> float:
        post_lapse = (
            self.w[11]
            * (difficulty ** (-self.w[12]))
            * (((stability + 1.0) ** self.w[13]) - 1.0)
            * math.exp(self.w[14] * (1.0 - retrievability))
        )
        return max(0.1, min(stability, post_lapse))

    def _compute_raw_stability_and_difficulty(
        self,
        card: FSRSCardInput,
        rating: FSRSRating,
        now_utc: datetime,
    ) -> tuple[float, float, float, int]:
        is_first_review = (
            card.state == "new"
            or card.last_reviewed_at is None
            or card.stability <= 0.0
        )
        if is_first_review:
            s_next = self._init_stability(rating)
            d_next = self._init_difficulty(rating)
            lapses = card.lapses + (1 if rating == 1 else 0)
            return s_next, d_next, 0.0, lapses

        assert card.last_reviewed_at is not None
        last_dt = (
            card.last_reviewed_at
            if card.last_reviewed_at.tzinfo is not None
            else card.last_reviewed_at.replace(tzinfo=UTC)
        )
        elapsed_days = max(0.0, (now_utc - last_dt).total_seconds() / 86400.0)
        retrievability = self.compute_retrievability(
            card.stability, elapsed_days
        )
        d_next = self._next_difficulty(card.difficulty, rating)

        if rating == 1:
            s_next = self._next_forget_stability(
                card.difficulty, card.stability, retrievability
            )
            return s_next, d_next, retrievability, card.lapses + 1

        if elapsed_days < 1.0 and card.state in ("learning", "relearning"):
            s_next = self._next_short_term_stability(card.stability, rating)
        else:
            s_next = self._next_recall_stability(
                card.difficulty, card.stability, retrievability, rating
            )
        return s_next, d_next, retrievability, card.lapses

    def schedule_review(
        self,
        card: FSRSCardInput,
        rating: FSRSRating,
        confidence_level: ConfidenceLevel = "medium",
        now: datetime | None = None,
    ) -> FSRSScheduleResult:
        """Calculate next FSRS v5 card parameters and due_date from a rating (1..4)."""
        if rating not in (1, 2, 3, 4):
            raise ValueError("FSRS rating must be 1, 2, 3, or 4.")

        now_utc = now or datetime.now(UTC)
        if now_utc.tzinfo is None:
            now_utc = now_utc.replace(tzinfo=UTC)

        is_correct = rating >= 2
        calibration = evaluate_calibration(
            confidence_level=confidence_level,
            is_correct=is_correct,
            rating=rating,
        )

        s_next, d_next, retrievability_before, lapses = (
            self._compute_raw_stability_and_difficulty(card, rating, now_utc)
        )

        # Metacognitive calibration penalty for high-confidence errors
        if calibration.illusion_of_competence:
            s_next = max(0.1, s_next * 0.75)
            d_next = self._clamp_difficulty(d_next + 0.6)

        if rating == 1:
            next_state: CardStateName = (
                "learning" if card.state == "new" else "relearning"
            )
            relearn_minutes = (
                5.0 if calibration.illusion_of_competence else 10.0
            )
            raw_interval_days = relearn_minutes / 1440.0
            due_date = now_utc + timedelta(minutes=relearn_minutes)
        elif rating == 2:
            raw_days = self.optimal_interval_days(s_next)
            if card.state in ("new", "learning", "relearning"):
                next_state = "learning"
                raw_interval_days = max(0.25, min(1.0, raw_days * 0.5))
            else:
                next_state = "review"
                raw_interval_days = max(1.0, raw_days)
            raw_interval_days = min(self.maximum_interval_days, raw_interval_days)
            due_date = now_utc + timedelta(days=raw_interval_days)
        elif rating == 3:
            next_state = "review"
            hard_s, _, _, _ = self._compute_raw_stability_and_difficulty(
                card, 2, now_utc
            )
            hard_floor = (
                max(0.25, min(1.0, self.optimal_interval_days(hard_s) * 0.5))
                if card.state in ("new", "learning", "relearning")
                else max(1.0, self.optimal_interval_days(hard_s))
            )
            raw_interval_days = min(
                self.maximum_interval_days,
                max(
                    hard_floor * 1.25,
                    self.optimal_interval_days(s_next),
                    1.2,
                ),
            )
            due_date = now_utc + timedelta(days=raw_interval_days)
        else:
            next_state = "review"
            good_s, _, _, _ = self._compute_raw_stability_and_difficulty(
                card, 3, now_utc
            )
            good_floor = max(1.2, self.optimal_interval_days(good_s))
            raw_interval_days = min(
                self.maximum_interval_days,
                max(
                    good_floor * 1.3,
                    self.optimal_interval_days(s_next),
                    4.0,
                ),
            )
            due_date = now_utc + timedelta(days=raw_interval_days)

        interval_days = round(raw_interval_days, 6)

        return FSRSScheduleResult(
            stability=round(s_next, 4),
            difficulty=d_next,
            due_date=due_date,
            interval_days=interval_days,
            retrievability_before=retrievability_before,
            lapses=lapses,
            state=next_state,
            last_reviewed_at=now_utc,
            calibration=calibration,
        )


default_fsrs_engine = FSRSEngine()
