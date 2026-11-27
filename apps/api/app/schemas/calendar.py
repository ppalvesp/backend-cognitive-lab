from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

StudyTimeSource = Literal["manual", "timer", "auto_attempt"]
ExperienceLevel = Literal["zero", "beginner", "intermediate"]


class StudyTimeLogCreate(BaseModel):
    study_date: date
    duration_minutes: int = Field(ge=1, le=720)
    source: StudyTimeSource = "manual"
    node_slug: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=280)


class StudyTimeLogRead(BaseModel):
    id: UUID
    study_date: date
    duration_minutes: int
    source: StudyTimeSource
    node_slug: str | None
    notes: str | None
    created_at: datetime


class CalendarDaySummary(BaseModel):
    date: date
    logged_minutes: int
    estimated_attempt_minutes: int
    total_minutes: int
    total_hours: float
    attempts_count: int
    sessions_count: int
    topics: list[str]
    intensity: int = Field(ge=0, le=4)
    entries: list[StudyTimeLogRead]


class StudyGoalRecommendation(BaseModel):
    horizon: Literal["daily", "weekly", "monthly", "yearly"]
    label: str
    recommended_hours: float
    actual_hours: float
    progress_pct: float
    recommended_days_per_week: int | None = None
    rationale: str


class StudyRecommendationsBundle(BaseModel):
    experience_level: ExperienceLevel
    profile_label: str
    daily: StudyGoalRecommendation
    weekly: StudyGoalRecommendation
    monthly: StudyGoalRecommendation
    yearly: StudyGoalRecommendation
    cognitive_tip: str


class StudyCalendarSummary(BaseModel):
    today_hours: float
    today_minutes: int
    week_hours: float
    month_hours: float
    year_hours: float
    streak_days: int
    best_streak_days: int
    days_studied_month: int
    days_studied_year: int


class StudyCalendarResponse(BaseModel):
    year: int
    month: int
    today: date
    summary: StudyCalendarSummary
    recommendations: StudyRecommendationsBundle
    days: list[CalendarDaySummary]
