from __future__ import annotations

from collections import Counter

from api.area_client import AreaClient
from api.hh_client import HHClient, HHVacancyPage
from models.search import SearchRequest
from producer.area_partitioner import AreaPartitioner
from utils.area_directory import AreaDirectory

MAX_RESULTS = 2000
PAGE_SIZE = 100

INTERSECTIONS = (
    {"experience": "noExperience", "professional_role": "97"},
    {"experience": "between1And3", "professional_role": "70"},
    {"experience": "noExperience", "professional_role": "58"},
)


class AuditSession:
    def __init__(self, client: HHClient) -> None:
        self.client = client
        self.requests = 0

    def get_page(self, request: SearchRequest, page: int) -> HHVacancyPage:
        self.requests += 1
        return self.client.get_vacancies(request=request, page=page)

    def collect_ids(
        self,
        request: SearchRequest,
        *,
        first_page: HHVacancyPage | None = None,
        limit: int | None = None,
    ) -> tuple[set[str], int]:
        ids: set[str] = set()
        records = 0
        response = first_page
        page = 0

        while True:
            if response is None:
                response = self.get_page(request, page)

            vacancies = response["vacancies"]
            records += len(vacancies)
            ids.update(str(v["vacancyId"]) for v in vacancies)

            if limit is not None and records >= limit:
                break

            next_page = response["next_page"]
            if next_page is None:
                break

            page = next_page
            response = None

        return ids, records


def collect_area_subtree(
    session: AuditSession,
    partitioner: AreaPartitioner,
    request: SearchRequest,
) -> dict:
    response = session.get_page(request, page=0)
    found = response["found"]

    result = {
        "area_id": request.params["area"],
        "found": found,
        "ids": set(),
        "records": 0,
        "unresolved": False,
        "children": [],
    }

    if found <= MAX_RESULTS:
        ids, records = session.collect_ids(
            request,
            first_page=response,
        )
        result["ids"] = ids
        result["records"] = records
        return result

    children = partitioner.child_requests(request)

    if not children:
        ids, records = session.collect_ids(
            request,
            first_page=response,
            limit=MAX_RESULTS,
        )
        result["ids"] = ids
        result["records"] = records
        result["unresolved"] = True
        return result

    for child_request in children:
        child_result = collect_area_subtree(
            session,
            partitioner,
            child_request,
        )
        result["children"].append(child_result)
        result["ids"].update(child_result["ids"])
        result["records"] += child_result["records"]
        result["unresolved"] |= child_result["unresolved"]

    return result


def flatten_area_leaves(node: dict) -> list[dict]:
    if not node["children"]:
        return [node]

    return [
        leaf
        for child in node["children"]
        for leaf in flatten_area_leaves(child)
    ]


def inspect_intersection(
    session: AuditSession,
    partitioner: AreaPartitioner,
    filters: dict[str, str],
) -> dict:
    request = SearchRequest.initial().with_params(filters)
    parent_response = session.get_page(request, page=0)
    parent_found = parent_response["found"]

    # The parent may exceed 2,000, so this is a sample, not a complete set.
    parent_ids, parent_records = session.collect_ids(
        request,
        first_page=parent_response,
        limit=MAX_RESULTS,
    )

    print(f"\n{'=' * 72}")
    print(f"Facet intersection: {filters}")
    print(f"{'=' * 72}")
    print(f"Parent found:          {parent_found:,}")
    print(f"Parent sampled IDs:    {len(parent_ids):,}")

    area_requests = partitioner.child_requests(request)
    roots = []

    for index, area_request in enumerate(area_requests, start=1):
        area_id = area_request.params["area"]
        result = collect_area_subtree(
            session,
            partitioner,
            area_request,
        )
        roots.append(result)

        print(
            f"  Area {area_id:>5}: "
            f"found={result['found']:>9,} "
            f"unique descendant IDs={len(result['ids']):>9,} "
            f"unresolved={result['unresolved']}"
        )

    root_sets = [root["ids"] for root in roots]
    area_union = set().union(*root_sets) if root_sets else set()

    total_area_ids = sum(len(ids) for ids in root_sets)
    overlap_excess = total_area_ids - len(area_union)

    root_overlaps = []
    for i, left in enumerate(roots):
        for right in roots[i + 1:]:
            shared = left["ids"] & right["ids"]
            if shared:
                root_overlaps.append({
                    "left": left["area_id"],
                    "right": right["area_id"],
                    "count": len(shared),
                })

    parent_covered = parent_ids & area_union
    parent_uncovered = parent_ids - area_union
    unresolved = any(root["unresolved"] for root in roots)

    print("\nArea reconciliation:")
    print(f"  Sum of root unique IDs: {total_area_ids:,}")
    print(f"  Area union:             {len(area_union):,}")
    print(f"  Duplicate excess:       {overlap_excess:,}")
    print(f"  Parent sample covered:  {len(parent_covered):,}/{len(parent_ids):,}")
    print(f"  Parent sample missing:  {len(parent_uncovered):,}")
    print(f"  Unresolved branches:    {unresolved}")

    print("\nOverlapping global root areas:")
    if root_overlaps:
        for overlap in sorted(
            root_overlaps,
            key=lambda item: item["count"],
            reverse=True,
        ):
            print(
                f"  {overlap['left']} <-> {overlap['right']}: "
                f"{overlap['count']:,}"
            )
    else:
        print("  None observed")

    leaves = [
        leaf
        for root in roots
        for leaf in flatten_area_leaves(root)
    ]
    oversized_leaves = [
        leaf for leaf in leaves
        if leaf["found"] > MAX_RESULTS
    ]

    print("\nSubdivision:")
    print(f"  Terminal area leaves:   {len(leaves):,}")
    print(f"  Unresolved leaves:      {len(oversized_leaves):,}")
    print(f"  Terminal unique IDs:    {len(area_union):,}")

    return {
        "filters": filters,
        "parent_found": parent_found,
        "parent_ids": parent_ids,
        "parent_records": parent_records,
        "roots": roots,
        "area_union": area_union,
        "root_overlaps": root_overlaps,
        "parent_uncovered": parent_uncovered,
        "unresolved": unresolved,
        "requests": session.requests,
    }


def main() -> None:
    with AreaClient() as area_client, HHClient() as hh_client:
        directory = AreaDirectory.load(area_client)
        partitioner = AreaPartitioner(directory)
        session = AuditSession(hh_client)

        results = []

        for filters in INTERSECTIONS:
            results.append(
                inspect_intersection(
                    session,
                    partitioner,
                    filters,
                )
            )

        print(f"\n{'=' * 72}")
        print("AUDIT TOTALS")
        print(f"{'=' * 72}")
        print(f"HTTP requests: {session.requests:,}")

        for result in results:
            print(
                f"{result['filters']}: "
                f"parent={result['parent_found']:,}, "
                f"area_union={len(result['area_union']):,}, "
                f"overlaps={sum(x['count'] for x in result['root_overlaps']):,}, "
                f"unresolved={result['unresolved']}"
            )


if __name__ == "__main__":
    main()
