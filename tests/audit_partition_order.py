from collections import Counter
from itertools import product

from api.hh_client import HHClient
from models.search import SearchRequest

MAX_RESULTS = 2000
DIMENSIONS = ("experience", "professional_role")


def get_groups(search_clusters, dimension):
    cluster = search_clusters.get(dimension)
    if cluster is None:
        return []
    return list(cluster["groups"].values())


def inspect_order(client, first_dimension, second_dimension):
    root = client.get_vacancies(SearchRequest.initial(), page=0)
    root_found = root["found"]
    first_groups = get_groups(root["search_clusters"], first_dimension)

    leaves = []
    requests = 1

    for first_group in first_groups:
        first_request = SearchRequest.initial().with_param(
            first_dimension, first_group["id"]
        )
        first_page = client.get_vacancies(first_request, page=0)
        requests += 1

        second_groups = get_groups(
            first_page["search_clusters"], second_dimension
        )

        if not second_groups:
            leaves.append({
                "filters": {first_dimension: first_group["id"]},
                "found": first_page["found"],
                "reason": f"no {second_dimension} groups",
            })
            continue

        for second_group in second_groups:
            leaf_request = first_request.with_param(
                second_dimension, second_group["id"]
            )
            leaf_page = client.get_vacancies(leaf_request, page=0)
            requests += 1

            leaves.append({
                "filters": {
                    first_dimension: first_group["id"],
                    second_dimension: second_group["id"],
                },
                "found": leaf_page["found"],
            })

    oversized = [leaf for leaf in leaves if leaf["found"] > MAX_RESULTS]
    sizes = [leaf["found"] for leaf in leaves]

    print(f"\n{'=' * 72}")
    print(f"{first_dimension} -> {second_dimension}")
    print(f"{'=' * 72}")
    print(f"Root found:          {root_found:,}")
    print(f"First-level groups:  {len(first_groups)}")
    print(f"Leaf queries:        {len(leaves):,}")
    print(f"HTTP requests:       {requests:,}")
    print(f"Leaf count sum:      {sum(sizes):,}")
    print(f"Largest leaf:        {max(sizes, default=0):,}")
    print(f"Oversized leaves:    {len(oversized):,}")
    print(f"Leaves <= 2,000:     {len(leaves) - len(oversized):,}")

    print("\nLargest leaves:")
    for leaf in sorted(leaves, key=lambda item: item["found"], reverse=True)[:15]:
        print(f"  {leaf['found']:>9,}  {leaf['filters']}")

    if oversized:
        print("\nOversized leaves by first-level group:")
        counts = Counter(
            leaf["filters"][first_dimension]
            for leaf in oversized
        )
        for group_id, count in counts.most_common():
            print(f"  {group_id}: {count}")

    return leaves


def main():
    with HHClient() as client:
        experience_first = inspect_order(
            client, "experience", "professional_role"
        )
        role_first = inspect_order(
            client, "professional_role", "experience"
        )


if __name__ == "__main__":
    main()
