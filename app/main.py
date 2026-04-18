from fastapi import FastAPI
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.api.auth import router as auth_router
from app.api.changes import router as changes_router
from app.api.dashboard import router as dashboard_router
from app.api.export import router as export_router
from app.api.networks import router as networks_router
from app.api.scans import router as scans_router
from app.api.websocket import router as ws_router
from app.rate_limit import limiter
from app.utils.logger import logger  # noqa: F401  initialise loguru
from app.utils.rate_limit_handler import rate_limit_exceeded_handler

app = FastAPI(
    title="NSAM",
    description="Network Scanner & Asset Manager",
    version="0.1.0",
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

app.include_router(auth_router)
app.include_router(networks_router)
app.include_router(scans_router)
app.include_router(changes_router)
app.include_router(dashboard_router)
app.include_router(export_router)
app.include_router(ws_router)


@app.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    return {"status": "ok"}
