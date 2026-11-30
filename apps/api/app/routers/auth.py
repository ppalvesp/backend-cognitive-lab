from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.security import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.models.progress import (
    AttemptLog,
    LearnerDoubt,
    StudyTimeLog,
    UserCardState,
)
from app.models.user import User
from app.schemas.auth import (
    AuthTokenResponse,
    ExperienceLevel,
    UserLoginRequest,
    UserOnboardingResponse,
    UserOnboardingUpdateRequest,
    UserRead,
    UserRegisterRequest,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def get_recommendation_for_level(
    level: ExperienceLevel | str,
) -> tuple[int, str, str]:
    if level == "zero":
        return (
            0,
            "web-real-life",
            "Modo Ponto de Partida Zero ativado! A Fase 0 (Fundações Mentais) foi desbloqueada com analogias do cotidiano e tutor paciente.",
        )
    if level == "intermediate":
        return (
            1,
            "http-https",
            "Perfil Intermediário configurado! Comece validando semântica HTTP/TLS ou explore diretamente a Fase 2 no grafo.",
        )
    return (
        1,
        "internet-basics",
        "Perfil Iniciante configurado! Seu ponto de partida recomendado é 'Como a Internet Funciona' na Fase 1.",
    )


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new learner account and issue a JWT token",
)
async def register_user(
    payload: UserRegisterRequest,
    session: AsyncSession = Depends(get_db_session),
) -> AuthTokenResponse:
    normalized_email = payload.email.strip().lower()
    existing_result = await session.execute(
        select(User).where(User.email == normalized_email)
    )
    if existing_result.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=normalized_email,
        password_hash=hash_password(payload.password),
        name=payload.name.strip(),
        experience_level=payload.experience_level,
        onboarding_completed=payload.onboarding_completed,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)

    token, expires_in = create_access_token(subject=user.id, email=user.email)
    return AuthTokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserRead.model_validate(user),
    )


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    summary="Authenticate with email and password (JSON) and return a JWT token",
)
async def login_user(
    payload: UserLoginRequest,
    session: AsyncSession = Depends(get_db_session),
) -> AuthTokenResponse:
    normalized_email = payload.email.strip().lower()
    result = await session.execute(
        select(User).where(User.email == normalized_email)
    )
    user = result.scalar_one_or_none()
    if user is None or not verify_password(
        payload.password, user.password_hash
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token, expires_in = create_access_token(subject=user.id, email=user.email)
    return AuthTokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserRead.model_validate(user),
    )


@router.post(
    "/token",
    summary="OAuth2 form-compatible token endpoint for OpenAPI interactive docs",
)
async def login_oauth2_token(
    form_data: OAuth2PasswordRequestForm = Depends(),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    normalized_email = form_data.username.strip().lower()
    result = await session.execute(
        select(User).where(User.email == normalized_email)
    )
    user = result.scalar_one_or_none()
    if user is None or not verify_password(
        form_data.password, user.password_hash
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token, expires_in = create_access_token(subject=user.id, email=user.email)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
    }


@router.get(
    "/me",
    response_model=UserRead,
    summary="Return the currently authenticated learner profile",
)
async def read_current_user(
    current_user: User = Depends(get_current_user),
) -> UserRead:
    return UserRead.model_validate(current_user)


@router.patch(
    "/me/onboarding",
    response_model=UserOnboardingResponse,
    summary="Update diagnostic experience_level and unlock Phase 0 when starting from zero",
)
async def update_onboarding_level(
    payload: UserOnboardingUpdateRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> UserOnboardingResponse:
    current_user.experience_level = payload.experience_level
    current_user.onboarding_completed = True
    if payload.name is not None:
        current_user.name = payload.name.strip()

    await session.commit()
    await session.refresh(current_user)

    rec_phase, rec_slug, message = get_recommendation_for_level(
        current_user.experience_level
    )
    return UserOnboardingResponse(
        user=UserRead.model_validate(current_user),
        recommended_phase=rec_phase,
        recommended_start_slug=rec_slug,
        phase_0_unlocked=current_user.experience_level == "zero",
        guidance_message=message,
    )


@router.post(
    "/me/reset",
    response_model=UserRead,
    summary="Reset learner progress, FSRS states, study calendar logs, and experience level",
)
async def reset_current_user_profile(
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> UserRead:
    await session.execute(
        delete(AttemptLog).where(AttemptLog.user_id == current_user.id)
    )
    await session.execute(
        delete(UserCardState).where(UserCardState.user_id == current_user.id)
    )
    await session.execute(
        delete(StudyTimeLog).where(StudyTimeLog.user_id == current_user.id)
    )
    await session.execute(
        delete(LearnerDoubt).where(LearnerDoubt.user_id == current_user.id)
    )

    current_user.experience_level = "zero"
    current_user.onboarding_completed = False

    await session.commit()
    await session.refresh(current_user)
    return UserRead.model_validate(current_user)
