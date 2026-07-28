from fastapi import APIRouter
from kai_core import config

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "env": config.KAI_ENV, "region": config.AWS_REGION}
