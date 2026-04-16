from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.api.networks import router as networks_router
from app.utils.logger import logger  # noqa: F401  initialise loguru

app = FastAPI(
    title="NSAM",
    description="Network Scanner & Asset Manager",
    version="0.1.0",
)

app.include_router(auth_router)
app.include_router(networks_router)


@app.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    return {"status": "ok"}
