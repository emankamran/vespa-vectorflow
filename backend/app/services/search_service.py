"""Search execution: strategy YQL builders, Vespa requests, response mapping.

All retrieval and ranking execute inside Vespa (SRS §2.3 — nothing simulated);
this service builds requests and maps responses. Live-verified Vespa facts
used here (8.797.12):
  - string attribute filters: `category matches "x"`; arrays: `tags contains "x"`
  - hybrid: `{totalTargetHits: N}nearestNeighbor(embedding, q) or userQuery()`
    with `type: weakAnd`
  - match features require `ranking.listFeatures: "true"` and arrive at
    hit `fields.matchfeatures`
"""

from __future__ import annotations

import json
import time
from typing import Any

import anyio

from app.core.config import Settings
from app.core.errors import ValidationError
from app.db.repositories.query_log import QueryLogRepository
from app.schemas.search import (
    CompareRequest,
    CompareResponse,
    OverlapEntry,
    RankingParameters,
    SearchFilters,
    SearchRequest,
    SearchResultItem,
    SearchResponse,
    StrategyResults,
)
from app.services.embeddings import EmbeddingService
from app.services.vespa_client import VespaClient

STRATEGY_BASE_CONDITIONS: dict[str, str] = {
    "lexical": "userQuery()",
    "vector": "{totalTargetHits: 200}nearestNeighbor(embedding, q)",
    "hybrid": (
        "{totalTargetHits: 200}nearestNeighbor(embedding, q) or userQuery()"
    ),
}

DEFAULT_PROFILE: dict[str, str] = {
    "lexical": "bm25_only",
    "vector": "vector_only",
    "hybrid": "hybrid_weighted",
}

PROFILE_ALLOWED_STRATEGIES: dict[str, list[str]] = {
    "bm25_only": ["lexical"],
    "vector_only": ["vector"],
    "hybrid_weighted": ["hybrid"],
    "hybrid_reranked": ["hybrid"],
}

PROFILE_PARAMETERS: dict[str, dict[str, dict[str, Any]]] = {
    "bm25_only": {},
    "vector_only": {},
    "hybrid_weighted": {
        "w_bm25": {
            "default": 0.5, "minimum": 0.0, "maximum": 2.0,
            "description": "Weight of the calibrated BM25 signal.",
        },
        "w_vec": {
            "default": 0.5, "minimum": 0.0, "maximum": 2.0,
            "description": "Weight of the vector closeness signal.",
        },
        "tau": {
            "default": 8.92, "minimum": 0.1, "maximum": 100.0,
            "description": "BM25 saturation scale: bm25cal = bm25/(bm25+tau); "
            "8.92 = median measured BM25 sum on techdocs-v1 (calibrates "
            "a typical good hit to 0.5).",
        },
    },
    "hybrid_reranked": {
        "tau": {
            "default": 8.92, "minimum": 0.1, "maximum": 100.0,
            "description": "BM25 saturation scale (fusion in both phases); "
            "8.92 = median measured BM25 sum on techdocs-v1.",
        },
        "w_title_match": {
            "default": 0.25, "minimum": 0.0, "maximum": 1.0,
            "description": "Weight of the fieldMatch(title) reranking signal.",
        },
    },
}


class SearchService:
    def __init__(
        self,
        vespa: VespaClient,
        embedder: EmbeddingService,
        query_log: QueryLogRepository,
        settings: Settings,
    ) -> None:
        self._vespa = vespa
        self._embedder = embedder
        self._query_log = query_log
        self._settings = settings

    # ---------------------------------------------------------- validation

    def resolve_configuration(
        self,
        strategy: str,
        profile: str | None,
        parameters: RankingParameters,
    ) -> tuple[str, dict[str, float]]:
        """Validate strategy/profile/parameters without executing a query.

        Used by the evaluation runner to record the exact configuration of a
        run before the (long) execution starts.
        """
        resolved_profile = self._resolve_profile(strategy, profile)
        return resolved_profile, self._resolve_parameters(
            resolved_profile, parameters
        )

    def _resolve_profile(
        self, strategy: str, profile: str | None
    ) -> str:
        if profile is None:
            return DEFAULT_PROFILE[strategy]
        allowed = PROFILE_ALLOWED_STRATEGIES.get(profile, [])
        if strategy not in allowed:
            raise ValidationError(
                f"Ranking profile '{profile}' is not compatible with "
                f"strategy '{strategy}'",
                detail=f"Allowed strategies for '{profile}': {allowed}",
            )
        return profile

    def _resolve_parameters(
        self, profile: str, parameters: RankingParameters
    ) -> dict[str, float]:
        allowed = PROFILE_PARAMETERS[profile]
        used: dict[str, float] = {}
        for name, spec in allowed.items():
            value = getattr(parameters, name)
            used[name] = float(value if value is not None else spec["default"])
        # Reject parameters that the selected profile does not support so the
        # playground never silently ignores user input.
        supplied = {
            name
            for name, value in (
                ("w_bm25", parameters.w_bm25), ("w_vec", parameters.w_vec),
                ("tau", parameters.tau),
                ("w_title_match", parameters.w_title_match),
            ) if value is not None
        }
        unsupported = supplied - set(allowed)
        if unsupported:
            raise ValidationError(
                f"Parameters {sorted(unsupported)} are not supported by "
                f"ranking profile '{profile}'",
                detail=f"Supported: {sorted(allowed)}",
            )
        return used

    # ------------------------------------------------------------- building

    def _build_yql(self, strategy: str, filters: SearchFilters) -> str:
        base = STRATEGY_BASE_CONDITIONS[strategy]
        conditions: list[str] = []
        if filters.category:
            conditions.append(f"category matches {json.dumps(filters.category)}")
        if filters.doc_type:
            conditions.append(f"doc_type matches {json.dumps(filters.doc_type)}")
        for tag in filters.tags:
            conditions.append(f"tags contains {json.dumps(tag)}")
        if conditions:
            # Parenthesize the retrieval condition: infix `and` binds tighter
            # than `or`, so unparenthesized hybrid + filter would apply the
            # filter to the userQuery() side only (verified live).
            base = f"({base})"
            conditions.insert(0, base)
        else:
            conditions.insert(0, base)
        return f"select * from {self._vespa.doc_type} where {' and '.join(conditions)}"

    def _build_body(
        self,
        yql: str,
        query_text: str,
        profile: str,
        limit: int,
        used_parameters: dict[str, float],
        query_vector: list[float] | None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "yql": yql,
            "query": query_text,
            "ranking.profile": profile,
            "ranking.listFeatures": "true",
            "summary": "search",
            "hits": limit,
            "timeout": f"{self._settings.query_timeout_ms}ms",
        }
        if "userQuery()" in yql:
            body["type"] = "weakAnd"
        if query_vector is not None:
            body["input.query(q)"] = query_vector
        for name, value in used_parameters.items():
            body[f"ranking.features.query({name})"] = str(value)
        return body

    # ------------------------------------------------------------ execution

    def _map_hits(self, children: list[dict[str, Any]]) -> list[SearchResultItem]:
        items: list[SearchResultItem] = []
        for child in children:
            fields = child.get("fields", {})
            documentid = fields.get("documentid", "")
            doc_id = documentid.split("::", 1)[-1] if documentid else ""
            signals_raw = fields.get("matchfeatures", {})
            signals = {
                name: float(value)
                for name, value in signals_raw.items()
                if isinstance(value, (int, float))
            }
            items.append(
                SearchResultItem(
                    id=doc_id,
                    title=fields.get("title", ""),
                    snippet=fields.get("snippet", ""),
                    category=fields.get("category", ""),
                    doc_type=fields.get("doc_type", ""),
                    source_filename=fields.get("source_filename"),
                    score=float(child.get("relevance", 0.0)),
                    signals=signals,
                )
            )
        return items

    async def _execute(
        self,
        *,
        query_text: str,
        strategy: str,
        profile: str,
        limit: int,
        filters: SearchFilters,
        used_parameters: dict[str, float],
        query_vector: list[float] | None,
    ) -> tuple[list[SearchResultItem], int, float]:
        yql = self._build_yql(strategy, filters)
        body = self._build_body(
            yql, query_text, profile, limit, used_parameters, query_vector
        )
        started = time.perf_counter()
        data = await self._vespa.query(body)
        vespa_latency_ms = (time.perf_counter() - started) * 1000
        root = data.get("root", {})
        children = root.get("children") or []
        items = self._map_hits(children)
        total = root.get("fields", {}).get("totalCount")
        return items, (total if isinstance(total, int) else len(items)), vespa_latency_ms

    async def search(self, request: SearchRequest) -> SearchResponse:
        profile = self._resolve_profile(request.strategy, request.ranking_profile)
        used_parameters = self._resolve_parameters(profile, request.parameters)

        started = time.perf_counter()
        embedding_latency_ms = 0.0
        query_vector: list[float] | None = None
        if request.strategy in ("vector", "hybrid"):
            embed_started = time.perf_counter()
            query_vector = await anyio.to_thread.run_sync(
                self._embedder.embed_query, request.query
            )
            embedding_latency_ms = (time.perf_counter() - embed_started) * 1000

        items, total, vespa_latency_ms = await self._execute(
            query_text=request.query,
            strategy=request.strategy,
            profile=profile,
            limit=request.limit,
            filters=request.filters,
            used_parameters=used_parameters,
            query_vector=query_vector,
        )
        latency_ms = (time.perf_counter() - started) * 1000
        self._query_log.add(request.query, request.strategy, profile, latency_ms)
        return SearchResponse(
            query=request.query,
            strategy=request.strategy,
            ranking_profile=profile,
            parameters_used=used_parameters,
            results=items,
            total_results=total,
            latency_ms=round(latency_ms, 3),
            embedding_latency_ms=round(embedding_latency_ms, 3),
            vespa_query_latency_ms=round(vespa_latency_ms, 3),
        )

    async def compare(self, request: CompareRequest) -> CompareResponse:
        """Same query through all three strategies, identical limits (FR-05.7)."""
        started = time.perf_counter()
        embedding_latency_ms = 0.0
        query_vector: list[float] | None = None
        embed_started = time.perf_counter()
        query_vector = await anyio.to_thread.run_sync(
            self._embedder.embed_query, request.query
        )
        embedding_latency_ms = (time.perf_counter() - embed_started) * 1000

        strategy_results: dict[str, StrategyResults] = {}
        by_strategy: dict[str, list[SearchResultItem]] = {}
        for strategy in ("lexical", "vector", "hybrid"):
            profile = DEFAULT_PROFILE[strategy]
            used_parameters = self._resolve_parameters(
                profile, request.parameters
            )
            strategy_started = time.perf_counter()
            items, total, vespa_latency_ms = await self._execute(
                query_text=request.query,
                strategy=strategy,
                profile=profile,
                limit=request.limit,
                filters=request.filters,
                used_parameters=used_parameters,
                query_vector=query_vector,
            )
            latency_ms = (time.perf_counter() - strategy_started) * 1000
            strategy_results[strategy] = StrategyResults(
                strategy=strategy,
                ranking_profile=profile,
                results=items,
                total_results=total,
                latency_ms=round(latency_ms, 3),
                vespa_query_latency_ms=round(vespa_latency_ms, 3),
            )
            by_strategy[strategy] = items
            self._query_log.add(request.query, strategy, profile, latency_ms)

        overlap = self._compute_overlap(by_strategy)
        return CompareResponse(
            query=request.query,
            limit=request.limit,
            embedding_latency_ms=round(embedding_latency_ms, 3),
            total_latency_ms=round((time.perf_counter() - started) * 1000, 3),
            strategies=strategy_results,
            overlap=overlap,
        )

    @staticmethod
    def _compute_overlap(
        by_strategy: dict[str, list[SearchResultItem]],
    ) -> list[OverlapEntry]:
        """Documents appearing in multiple strategies, positions, uniqueness."""
        positions: dict[str, dict[str, int]] = {}
        titles: dict[str, str] = {}
        for strategy, items in by_strategy.items():
            for position, item in enumerate(items, start=1):
                positions.setdefault(item.id, {})[strategy] = position
                titles[item.id] = item.title
        entries: list[OverlapEntry] = []
        for doc_id, pos_map in positions.items():
            strategies = sorted(pos_map)
            entries.append(
                OverlapEntry(
                    document_id=doc_id,
                    title=titles[doc_id],
                    strategies=strategies,
                    positions=pos_map,
                    unique_to=strategies[0] if len(strategies) == 1 else None,
                )
            )
        # Documents found by multiple strategies first, then by best position.
        entries.sort(key=lambda e: (-len(e.strategies), min(e.positions.values())))
        return entries
