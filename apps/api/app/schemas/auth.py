import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

ExperienceLevel = Literal["zero", "beginner", "intermediate"]


class UserRegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(
        min_length=8,
        max_length=128,
        description="Plain-text password (minimum 8 characters).",
    )
    name: str = Field(min_length=2, max_length=120)
    experience_level: ExperienceLevel = "beginner"
    onboarding_completed: bool = False


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOnboardingUpdateRequest(BaseModel):
    experience_level: ExperienceLevel
    name: str | None = Field(default=None, min_length=2, max_length=120)


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    name: str
    experience_level: ExperienceLevel
    onboarding_completed: bool
    created_at: datetime


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserRead


class UserOnboardingResponse(BaseModel):
    user: UserRead
    recommended_phase: int
    recommended_start_slug: str
    phase_0_unlocked: bool
    guidance_message: str
