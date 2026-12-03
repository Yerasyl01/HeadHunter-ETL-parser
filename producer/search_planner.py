from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import TYPE_CHECKING

from exceptions.etl import (
    GroupDeadEndError,
    SearchDeadEndError,
    SearchPlanningError,
)
from models.hh import (
    ClusterCandidate,
    SearchCluster,
    SearchClusterGroup,
    SearchClusters,
)
from models.search import SearchRequest

if TYPE_CHECKING:
    from api.hh_client import HHClient

logger = logging.getLogger(__name__)

Plan = list[tuple[SearchRequest, int]]


class SearchPlanner:
    MAX_RESULTS = 2000

    ALLOWED_CLUSTERS = {
        "industry",
        "subIndustry",
        "professional_role",
        "experience",
        "employment_form",
        "work_format",
    }

    def __init__(self, client: HHClient) -> None:
        self._client = client
        self._planned_found = 0

    @property
    def planned_found(self) -> int:
        return self._planned_found

    def _dead_end(
        self,
        request: SearchRequest,
        found: int,
        depth: int,
        *,
        group: bool,
    ) -> SearchDeadEndError:
        exc = GroupDeadEndError if group else SearchDeadEndError
        return exc(
            "Cannot split search any further. "
            f"depth={depth} "
            f"found={found} "
            f"request={request.params}"
        )

    def _cluster_score(self, cluster: SearchCluster) -> int:
        return max(
            group["count"]
            for group in cluster["groups"].values()
        )

    def _candidate_clusters(
        self,
        request: SearchRequest,
        search_clusters: SearchClusters,
        indent: str,
    ) -> list[ClusterCandidate]:
        candidates: list[ClusterCandidate] = []

        for name, cluster in search_clusters.items():
            if name not in self.ALLOWED_CLUSTERS or name in request.params:
                continue
            if name == "subIndustry" and "." in request.params.get("industry", ""):
                continue

            groups = cluster["groups"]
            if not groups:
                continue

            score = self._cluster_score(cluster)
            logger.info(
                "%sRemaining cluster %-22s groups=%3d largest=%5d",
                indent,
                name,
                len(groups),
                score,
            )
            candidates.append((score, name, cluster))

        return sorted(candidates, key=lambda candidate: candidate[0])

    def _child_request(
        self,
        request: SearchRequest,
        cluster_name: str,
        group: SearchClusterGroup,
    ) -> SearchRequest:
        query = group.get("query")
        if query:
            key, separator, value = query.partition("=")
            if not separator or not key:
                raise SearchPlanningError(
                    f"Cluster '{cluster_name}' group '{group['title']}' "
                    f"has an invalid query: {query!r}"
                )
            if key in request.params:
                raise SearchPlanningError(
                    f"Cluster '{cluster_name}' group '{group['title']}' "
                    f"would replace existing search parameter '{key}'."
                )
            child = request.with_param(key, value)
        else:
            child = request.with_param(cluster_name, str(group["id"]))

        if child.params == request.params:
            raise SearchPlanningError(
                f"Cluster '{cluster_name}' group '{group['title']}' "
                "did not modify the request."
            )

        return child

    def _plan(
        self,
        request: SearchRequest,
        depth: int = 0,
        ancestors: frozenset[frozenset[tuple[str, str]]] = frozenset(),
    ) -> Plan:
        key = frozenset(request.params.items())
        if key in ancestors:
            raise self._dead_end(
                request,
                found=0,
                depth=depth,
                group=depth > 0,
            )

        next_ancestors = ancestors | {key}
        response = self._client.get_vacancies(request=request, page=0)
        found_vacancies = response["found"]
        indent = "  " * depth

        logger.info(
            "%sPlanning %s -> %d vacancies",
            indent,
            request.params,
            found_vacancies,
        )

        if found_vacancies <= self.MAX_RESULTS:
            return [(request, found_vacancies)]

        candidates = self._candidate_clusters(
            request,
            response["search_clusters"],
            indent,
        )
        if not candidates:
            raise self._dead_end(
                request,
                found_vacancies,
                depth,
                group=depth > 0,
            )

        for index, (_, cluster_name, cluster) in enumerate(candidates, start=1):
            groups = cluster["groups"]
            logger.info(
                "%sTrying cluster [%d/%d] '%s'",
                indent,
                index,
                len(candidates),
                cluster_name,
            )

            # Build the whole candidate in memory. Nothing is emitted unless
            # every group is recursively planned and the totals reconcile.
            candidate_plan: Plan = []
            try:
                for group_index, group in enumerate(groups.values(), start=1):
                    logger.info(
                        "%s[%d/%d] %s (facet count=%d)",
                        indent,
                        group_index,
                        len(groups),
                        group["title"],
                        group["count"],
                    )
                    child = self._child_request(request, cluster_name, group)
                    candidate_plan.extend(
                        self._plan(
                            child,
                            depth + 1,
                            next_ancestors,
                        )
                    )
            except SearchPlanningError as exc:
                logger.info(
                    "%sCluster [%d/%d] '%s' failed: %s",
                    indent,
                    index,
                    len(candidates),
                    cluster_name,
                    exc,
                )
                continue

            # Facet counts can be stale or incomplete. Compare the actual
            # totals returned by child searches with the actual parent count.
            # This detects gaps and overlaps when the facet groups are
            # mutually exclusive, as expected for a single cluster dimension.
            partition_found = sum(found for _, found in candidate_plan)
            if partition_found != found_vacancies:
                logger.warning(
                    "%sRejected cluster '%s': child total=%d, parent total=%d",
                    indent,
                    cluster_name,
                    partition_found,
                    found_vacancies,
                )
                continue

            logger.info(
                "%sCluster [%d/%d] '%s' succeeded (%d leaves, %d vacancies)",
                indent,
                index,
                len(candidates),
                cluster_name,
                len(candidate_plan),
                partition_found,
            )
            return candidate_plan

        raise self._dead_end(
            request,
            found_vacancies,
            depth,
            group=depth > 0,
        )

    def plan(self) -> Iterator[tuple[SearchRequest, int]]:
        self._planned_found = 0
        planned = self._plan(SearchRequest.initial())
        self._planned_found = sum(found for _, found in planned)
        yield from planned
