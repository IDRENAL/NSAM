from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, status
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession
from app.models import ChangeEvent, Host, Network
from app.schemas.change_event import ChangeEventPage

router = APIRouter(tags=["changes"])


@router.get(
    "/networks/{network_id}/changes",
    response_model=ChangeEventPage,
)
async def list_network_changes(
    network_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    owns = await db.scalar(
        select(Network.id).where(
            Network.id == network_id,
            Network.user_id == user.id,
        )
    )
    if owns is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Network not found",
        )

    total = await db.scalar(
        select(func.count())
        .select_from(ChangeEvent)
        .where(ChangeEvent.network_id == network_id)
    )
    items = (
        await db.scalars(
            select(ChangeEvent)
            .where(ChangeEvent.network_id == network_id)
            .order_by(ChangeEvent.detected_at.desc(), ChangeEvent.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()

    return {
        "items": list(items),
        "total": total or 0,
        "limit": limit,
        "offset": offset,
    }


@router.get(
    "/hosts/{host_id}/history",
    response_model=ChangeEventPage,
)
async def list_host_history(
    host_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    owns = await db.scalar(
        select(Host.id)
        .join(Network, Network.id == Host.network_id)
        .where(
            Host.id == host_id,
            Network.user_id == user.id,
        )
    )
    if owns is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Host not found",
        )

    total = await db.scalar(
        select(func.count())
        .select_from(ChangeEvent)
        .where(ChangeEvent.host_id == host_id)
    )
    items = (
        await db.scalars(
            select(ChangeEvent)
            .where(ChangeEvent.host_id == host_id)
            .order_by(ChangeEvent.detected_at.desc(), ChangeEvent.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()

    return {
        "items": list(items),
        "total": total or 0,
        "limit": limit,
        "offset": offset,
    }
