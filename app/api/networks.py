from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.models import Network
from app.schemas.network import NetworkCreate, NetworkOut, NetworkUpdate

router = APIRouter(prefix="/networks", tags=["networks"])


@router.post("", response_model=NetworkOut, status_code=status.HTTP_201_CREATED)
async def create_network(
    payload: NetworkCreate,
    user: CurrentUser,
    db: DbSession,
) -> Network:
    network = Network(
        user_id=user.id,
        name=payload.name,
        subnet=str(payload.subnet),
        scan_interval_min=payload.scan_interval_min,
        is_active=payload.is_active,
        notify_on_types=[t.value for t in payload.notify_on_types],
        alert_email_enabled=payload.alert_email_enabled,
        alert_telegram_enabled=payload.alert_telegram_enabled,
    )
    db.add(network)
    await db.commit()
    await db.refresh(network)
    return network


@router.patch("/{network_id}", response_model=NetworkOut)
async def update_network(
    network_id: Annotated[int, Path(ge=1)],
    payload: NetworkUpdate,
    user: CurrentUser,
    db: DbSession,
) -> Network:
    network = await db.scalar(
        select(Network).where(
            Network.id == network_id,
            Network.user_id == user.id,
        ),
    )
    if network is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Network not found",
        )
    data = payload.model_dump(exclude_unset=True)
    if "notify_on_types" in data:
        data["notify_on_types"] = [t.value for t in data["notify_on_types"]]
    for key, value in data.items():
        setattr(network, key, value)
    await db.commit()
    await db.refresh(network)
    return network


@router.get("", response_model=list[NetworkOut])
async def list_networks(user: CurrentUser, db: DbSession) -> list[Network]:
    result = await db.scalars(
        select(Network)
        .where(Network.user_id == user.id)
        .order_by(Network.id),
    )
    return list(result)


@router.delete("/{network_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_network(
    network_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    db: DbSession,
) -> None:
    network = await db.scalar(
        select(Network).where(
            Network.id == network_id,
            Network.user_id == user.id,
        ),
    )
    if network is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Network not found",
        )
    await db.delete(network)
    await db.commit()
