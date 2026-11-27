from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.models.science import ScienceRef
from app.schemas.science import ScienceRefRead

router = APIRouter(prefix="/science", tags=["science"])


@router.get(
    "",
    response_model=list[ScienceRefRead],
    summary="List embedded cognitive science references and UI metacognition tips",
)
async def list_science_refs(
    principle_tag: str | None = Query(
        default=None, description="Optional filter by principle_tag"
    ),
    session: AsyncSession = Depends(get_db_session),
) -> list[ScienceRefRead]:
    stmt = select(ScienceRef).order_by(ScienceRef.year.asc())
    if principle_tag:
        stmt = stmt.where(ScienceRef.principle_tag == principle_tag.strip())

    result = await session.execute(stmt)
    return [
        ScienceRefRead.model_validate(item) for item in result.scalars().all()
    ]


@router.get(
    "/{principle_tag}",
    response_model=ScienceRefRead,
    summary="Retrieve a single cognitive science reference by principle_tag",
)
async def get_science_ref_by_tag(
    principle_tag: str,
    session: AsyncSession = Depends(get_db_session),
) -> ScienceRefRead:
    result = await session.execute(
        select(ScienceRef).where(
            ScienceRef.principle_tag == principle_tag.strip()
        )
    )
    item = result.scalar_one_or_none()
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Science reference '{principle_tag}' not found.",
        )
    return ScienceRefRead.model_validate(item)
