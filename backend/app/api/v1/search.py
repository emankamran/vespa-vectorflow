"""Search endpoints (SRS §7.2): search, compare, profile metadata."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_search_service
from app.schemas.search import (
    CompareRequest,
    CompareResponse,
    ProfileInfo,
    ProfileParameter,
    ProfilesResponse,
    SearchRequest,
    SearchResponse,
)
from app.services.search_service import (
    PROFILE_ALLOWED_STRATEGIES,
    PROFILE_PARAMETERS,
    SearchService,
)

router = APIRouter(tags=["search"])


@router.post("/search", response_model=SearchResponse)
async def search(
    request: SearchRequest,
    service: Annotated[SearchService, Depends(get_search_service)],
) -> SearchResponse:
    """Execute one search. Latency breakdown: end-to-end, embedding, Vespa."""
    return await service.search(request)


@router.post("/search/compare", response_model=CompareResponse)
async def search_compare(
    request: CompareRequest,
    service: Annotated[SearchService, Depends(get_search_service)],
) -> CompareResponse:
    """Run the same query through lexical, vector and hybrid strategies."""
    return await service.compare(request)


@router.get("/search/profiles", response_model=ProfilesResponse)
async def profiles() -> ProfilesResponse:
    """Ranking profiles with supported strategies and tunable parameters.

    Defaults mirror the deployed Vespa schema; changes are query-time only
    and never modify the deployed application package.
    """
    descriptions = {
        "bm25_only": "Pure lexical ranking: bm25(title) + bm25(content).",
        "vector_only": "Pure vector ranking: closeness(field, embedding).",
        "hybrid_weighted": (
            "Single-phase weighted fusion of calibrated BM25 and vector "
            "closeness; weights are query-time inputs."
        ),
        "hybrid_reranked": (
            "Two-phase hybrid: cheap fusion ranks the candidate pool, "
            "fieldMatch(title) reranks the top 100."
        ),
    }
    profile_infos = []
    for name, params in PROFILE_PARAMETERS.items():
        profile_infos.append(
            ProfileInfo(
                name=name,  # type: ignore[arg-type]
                strategies=PROFILE_ALLOWED_STRATEGIES[name],  # type: ignore[arg-type]
                parameters=[
                    ProfileParameter(
                        name=param_name,
                        default=spec["default"],
                        minimum=spec["minimum"],
                        maximum=spec["maximum"],
                        description=spec["description"],
                    )
                    for param_name, spec in params.items()
                ],
                description=descriptions[name],
            )
        )
    return ProfilesResponse(profiles=profile_infos)
