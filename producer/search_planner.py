from __future__ import annotations
import logging
from collections.abc import Iterator
from urllib.parse import parse_qsl
from models.search import SearchRequest
from models.hh import ClusterCandidate, SearchCluster, SearchClusterGroup, SearchClusters, HHVacancyPage
from exceptions.etl import GroupDeadEndError, SearchDeadEndError, SearchPlanningError
from producer.area_partitioner import AreaPartitionError, AreaPartitioner
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from api.hh_client import HHClient
logger = logging.getLogger(__name__)

Plan = list[tuple[SearchRequest, int]]
RequestKey = frozenset[tuple[str, str]]

class SearchPlanner:
    MAX_RESULTS = 2000
    # Provisionally trusted based on facet reconciliation
    # and sampled cross-group vacancy ID checks.
    TRUSTED_PARTITIONS = {
        "experience",
        "professional_role"
    }

    PARTITION_PRIORITY = {
        "experience": 0,
        "professional_role": 1
    }

    def __init__(
        self,
        client: HHClient,
        area_partitioner: AreaPartitioner,
    ) -> None:
        self._client = client
        self._area_partitioner = area_partitioner
        self._response_cache: dict[RequestKey, HHVacancyPage] = {}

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

    @staticmethod
    def _enabled_groups(cluster: SearchCluster) -> list[SearchClusterGroup]:
        return [
            group
            for group in cluster["groups"].values()
            if not group.get("disabled", False)
        ]

    def _cluster_score(self, cluster: SearchCluster) -> int:
        return max(
            group["count"]
            for group in self._enabled_groups(cluster)
        )

    def _facet_total(self, cluster: SearchCluster) -> int:
        return sum(
            group["count"]
            for group in self._enabled_groups(cluster)
        )

    def _candidate_clusters(
        self,
        request: SearchRequest,
        search_clusters: SearchClusters,
        indent: str,
    ) -> list[ClusterCandidate]:
        candidates: list[ClusterCandidate] = []
        for name, cluster in search_clusters.items():
            if name not in self.TRUSTED_PARTITIONS:
                continue
            if name in request.params:
                continue
            groups = self._enabled_groups(cluster)
            if not groups:
                continue
            score = self._cluster_score(cluster)
            logger.info(
                "%sRemaining partition %-22s groups=%3d largest=%5d",
                indent,
                name,
                len(groups),
                score,
            )
            candidates.append((score, name, cluster))
        return sorted(
            candidates,
            key=lambda candidate: (
                self.PARTITION_PRIORITY[candidate[1]],
                candidate[0],
            ),
        )

    def _child_request(
        self,
        request: SearchRequest,
        cluster_name: str,
        group: SearchClusterGroup,
    ) -> SearchRequest:
        query = group.get("query")
        if query:
            params = parse_qsl(
                query.lstrip("?"),
                keep_blank_values=True,
            )
            if not params:
                raise SearchPlanningError(
                    f"Cluster '{cluster_name}' group '{group['title']}' "
                    f"has an invalid query: {query!r}"
                )
            keys = [key for key, _ in params]
            if len(keys) != len(set(keys)):
                raise SearchPlanningError(
                    f"Cluster '{cluster_name}' group '{group['title']}' "
                    f"contains duplicate query parameters: {query!r}"
                )
            child = request
            for key, value in params:
                if not key:
                    raise SearchPlanningError(
                        f"Cluster '{cluster_name}' group '{group['title']}' "
                        "contains an empty parameter name."
                    )
                if key in request.params and request.params[key] != value:
                    raise SearchPlanningError(
                        f"Cluster '{cluster_name}' group '{group['title']}' "
                        f"would replace existing parameter '{key}'."
                    )
                child = child.with_param(key, value)
        else:
            child = request.with_param(
                cluster_name,
                group["id"],
            )
        if child.params == request.params:
            raise SearchPlanningError(
                f"Cluster '{cluster_name}' group '{group['title']}' "
                "did not modify the request."
            )
        return child

    def _get_response(self, request: SearchRequest) -> HHVacancyPage:
        key = frozenset(request.params.items())
        if key not in self._response_cache:
            self._response_cache[key] = self._client.get_vacancies(
                request=request,
                page=0,
            )
        return self._response_cache[key]

    def _plan(
        self,
        request: SearchRequest,
        depth: int = 0,
        ancestors: frozenset[RequestKey] = frozenset(),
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
        indent = "  " * depth
        response = self._get_response(request=request)
        found_vacancies = response["found"]
        logger.info(
            "%sPlanning %s -> %d vacancies",
            indent,
            request.params,
            found_vacancies,
        )
        # A leaf is determined by the actual search response,
        # never by the approximate facet count.
        if found_vacancies <= self.MAX_RESULTS:
            return [(request, found_vacancies)]

        candidates = self._candidate_clusters(
            request,
            response["search_clusters"],
            indent,
        )
        for index, (_, cluster_name, cluster) in enumerate(candidates, start=1):
            groups = self._enabled_groups(cluster)
            # Validate facet coverage before making recursive requests.
            # This is a consistency check, not mathematical proof of
            # disjointness; dimensions are provisionally trusted separately.
            facet_total = self._facet_total(cluster)
            if facet_total != found_vacancies:
                logger.warning(
                    "%sRejected partition '%s': "
                    "facet total=%d, parent=%d",
                    indent,
                    cluster_name,
                    facet_total,
                    found_vacancies,
                )
                continue
            logger.info(
                "%sTrying partition [%d/%d] '%s'",
                indent,
                index,
                len(candidates),
                cluster_name,
            )
            # Transactional planning: don't emit any leaf until every
            # group in this candidate has been successfully planned.
            candidate_plan: Plan = []
            try:
                for group_index, group in enumerate(groups, start=1):
                    logger.info(
                        "%s[%d/%d] %s (facet count=%d)",
                        indent,
                        group_index,
                        len(groups),
                        group["title"],
                        group["count"],
                    )
                    child = self._child_request(
                        request,
                        cluster_name,
                        group,
                    )
                    group_plan = self._plan(
                        child,
                        depth + 1,
                        next_ancestors,
                    )
                    group_actual = sum(
                        found for _, found in group_plan
                    )
                    if group_actual != group["count"]:
                        logger.warning(
                            "%sGroup '%s': facet=%d actual=%d delta=%+d",
                            indent,
                            group["title"],
                            group["count"],
                            group_actual,
                            group_actual - group["count"],
                        )
                    candidate_plan.extend(group_plan)
            except SearchPlanningError as exc:
                logger.info(
                    "%sPartition [%d/%d] '%s' failed: %s",
                    indent,
                    index,
                    len(candidates),
                    cluster_name,
                    exc,
                )
                continue
            candidate_actual = sum(
                found for _, found in candidate_plan
            )
            logger.info(
                "%sPartition [%d/%d] '%s' succeeded: "
                "leaves=%d parent=%d actual_children=%d delta=%+d",
                indent,
                index,
                len(candidates),
                cluster_name,
                len(candidate_plan),
                found_vacancies,
                candidate_actual,
                candidate_actual - found_vacancies,
            )
            return candidate_plan
        
        # Facet partitions have been exhausted. Try geographic subdivision.
        try:
            area_children = self._area_partitioner.child_requests(request)
        except AreaPartitionError as exc:
            logger.warning(
                "%sArea partitioning failed for %s: %s",
                indent,
                request.params,
                exc,
            )
        else:
            if not area_children:
                logger.info(
                    "%sArea has no children; cannot subdivide geographically.",
                )
            else:
                logger.info(
                    "%sTrying area partition: %d children",
                    indent,
                    len(area_children),
                )
                area_plan: Plan = []
                try:
                    for child_index, child in enumerate(
                        area_children, start=1
                    ):
                        logger.info(
                            "%sArea child [%d/%d]: %s",
                            indent,
                            child_index,
                            len(area_children),
                            child.params,
                        )
                        area_plan.extend(
                            self._plan(
                                child,
                                depth + 1,
                                next_ancestors,
                            )
                        )
                except SearchPlanningError as exc:
                    logger.info(
                        "%sArea partition failed: %s",
                        indent,
                        exc,
                    )
                else:
                    logger.info(
                        "%sArea partition succeeded: leaves=%d",
                        indent,
                        len(area_plan),
                    )
                    return area_plan

        raise self._dead_end(
            request,
            found_vacancies,
            depth,
            group=depth > 0,
        )

    def plan(self) -> Iterator[tuple[SearchRequest, int]]:
        planned = self._plan(SearchRequest.initial())
        planned_found = sum(found for _, found in planned)
        yield from planned
