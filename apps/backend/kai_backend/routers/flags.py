"""The flags report: conflicts, gaps and non-compliant claims."""

from fastapi import APIRouter
from kai_core import store
from kai_core.models import Flag, FlagType
from pydantic import BaseModel

router = APIRouter(tags=["flags"])


class FlagsResponse(BaseModel):
    flags: list[Flag]
    count: int
    by_type: dict[str, int]


@router.get("/flags", response_model=FlagsResponse)
def list_flags(product: str | None = None) -> FlagsResponse:
    flags = store.get_flags(product)
    by_type = {
        str(flag_type): sum(1 for flag in flags if flag.flag_type == flag_type)
        for flag_type in FlagType
    }
    return FlagsResponse(flags=flags, count=len(flags), by_type=by_type)
