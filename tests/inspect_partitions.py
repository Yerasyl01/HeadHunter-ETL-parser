
import math
from itertools import combinations
from urllib.parse import parse_qsl

from api.hh_client import HHClient
from models.search import SearchRequest


PAGE_SIZE = 100
MAX_PAGES = 20

# None means inspect every returned industry.
# Otherwise, use an industry ID, e.g. "41".
INDUSTRY_ID = "41"


def child_request(
    base: SearchRequest,
    dimension: str,
    group: dict,
) -> SearchRequest:
    query = group.get("query")

    if query:
        params = parse_qsl(query.lstrip("?"), keep_blank_values=True)
        if not params:
            raise ValueError(f"Invalid group query: {query!r}")

        child = base
        for key, value in params:
            child = child.with_param(key, value)
        return child

    return base.with_param(dimension, str(group["id"]))


def vacancy_ids(response: dict) -> set[str]:
    return {
        str(v["vacancyId"])
        for v in response["vacancies"]
    }


def collect_group(
    client: HHClient,
    request: SearchRequest,
) -> tuple[int, set[str], int]:
    """Return actual found count, sampled IDs, and pages fetched."""

    first = client.get_vacancies(request=request, page=0)
    found = first["found"]

    ids = vacancy_ids(first)
    duplicates = 0
    pages_to_fetch = min(MAX_PAGES, math.ceil(found / PAGE_SIZE))
    pages_fetched = 1 if pages_to_fetch else 0

    for page_no in range(1, pages_to_fetch):
        response = client.get_vacancies(
            request=request,
            page=page_no,
        )
        current_ids = vacancy_ids(response)

        duplicates += len(ids & current_ids)
        ids.update(current_ids)
        pages_fetched += 1

        if not response["vacancies"]:
            break

    if duplicates:
        print(f"  Duplicate IDs across pages: {duplicates}")

    return found, ids, pages_fetched


def inspect_subindustries(
    client: HHClient,
    base: SearchRequest,
    industry_group: dict,
) -> None:
    industry_request = child_request(
        base,
        "industry",
        industry_group,
    )

    industry_response = client.get_vacancies(
        request=industry_request,
        page=0,
    )

    industry_found = industry_response["found"]
    industry_ids = vacancy_ids(industry_response)

    print("\n" + "=" * 85)
    print(f"Industry: {industry_group['title']}")
    print(f"Industry ID: {industry_group['id']}")
    print(f"Industry facet count: {industry_group['count']:,}")
    print(f"Industry actual count: {industry_found:,}")

    cluster = industry_response["search_clusters"].get("subIndustry")

    if not cluster or not cluster["groups"]:
        print("No subIndustry groups returned.")
        return

    groups = cluster["groups"]
    enabled_groups = [
        group
        for group in groups.values()
        if not group.get("disabled", False)
    ]

    facet_total = sum(group["count"] for group in enabled_groups)
    actual_total = 0
    ids_by_group = {}

    print(f"\nSubindustry groups: {len(enabled_groups)}")
    print(f"Subindustry facet total: {facet_total:,}")
    print(f"Facet difference: {facet_total - industry_found:+,}")
    print()

    for group in enabled_groups:
        request = child_request(
            industry_request,
            "subIndustry",
            group,
        )

        actual, ids, pages = collect_group(client, request)

        facet = group["count"]
        actual_total += actual
        ids_by_group[group["id"]] = ids

        print(
            f"{group['title']:<40}"
            f" facet={facet:>9,}"
            f" actual={actual:>9,}"
            f" delta={actual - facet:>+7,}"
            f" sampled_ids={len(ids):>5,}"
            f" pages={pages:>2}"
        )

        # Useful for verifying how HH represents subindustry selection.
        if group.get("query"):
            print(f"    query: {group['query']}")

    print("\nSubindustry actual total:", f"{actual_total:,}")
    print("Industry difference:", f"{actual_total - industry_found:+,}")

    # Check overlaps between subindustries of this particular industry.
    print("\nPairwise subindustry intersections:")

    overlap_found = False

    for (name_a, ids_a), (name_b, ids_b) in combinations(
        ids_by_group.items(), 2
    ):
        overlap = ids_a & ids_b

        if overlap:
            overlap_found = True
            print(f"{name_a} ∩ {name_b}: {len(overlap)} shared IDs")
            print("  Examples:", sorted(overlap)[:10])

    if not overlap_found:
        print("No overlaps found in sampled IDs.")

    # Check coverage of the industry's first page.
    child_union = set().union(*ids_by_group.values()) if ids_by_group else set()
    missing = industry_ids - child_union

    print("\nIndustry first-page coverage:")
    print(f"Parent IDs sampled: {len(industry_ids)}")
    print(f"Missing from subindustries: {len(missing)}")

    if missing:
        print("Examples:", sorted(missing)[:10])


def main() -> None:
    base = SearchRequest.initial()

    with HHClient() as client:
        initial = client.get_vacancies(
            request=base,
            page=0,
        )

        industry_groups = initial["search_clusters"]["industry"]["groups"]

        selected = [
            group
            for group in industry_groups.values()
            if INDUSTRY_ID is None
            or str(group["id"]) == INDUSTRY_ID
        ]

        if not selected:
            raise ValueError(
                f"Industry {INDUSTRY_ID!r} was not returned "
                "in the initial search clusters."
            )

        print(f"Industries selected: {len(selected)}")

        for industry_group in selected:
            inspect_subindustries(
                client,
                base,
                industry_group,
            )


if __name__ == "__main__":
    main()
