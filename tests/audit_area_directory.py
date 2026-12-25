from __future__ import annotations

import argparse
from collections import defaultdict

from api.area_client import AreaClient
from api.hh_client import HHClient
from models.search import SearchRequest
from producer.area_partitioner import AreaPartitioner
from utils.area_directory import AreaDirectory


def collect_sample(
    client: HHClient,
    request: SearchRequest,
    max_pages: int,
    first_page: dict | None = None,
) -> tuple[int, set[str], int, dict[str, dict]]:
    ids: set[str] = set()
    records: dict[str, dict] = {}
    duplicates = 0
    found = 0
    page_number = 0
    pages_read = 0
    seen_pages = {0}

    while pages_read < max_pages:
        response = (
            first_page
            if page_number == 0 and first_page is not None
            else client.get_vacancies(request, page_number)
        )

        if pages_read == 0:
            found = response["found"]

        page_ids = []

        for vacancy in response["vacancies"]:
            vacancy_id = vacancy.get("vacancyId")
            if vacancy_id is None:
                continue

            vacancy_id = str(vacancy_id)
            page_ids.append(vacancy_id)

            address = vacancy.get("address") or {}
            records.setdefault(vacancy_id, {
                "area": vacancy.get("area"),
                "address_city": address.get("city"),
            })

        page_unique = set(page_ids)
        duplicates += len(page_ids) - len(page_unique)
        duplicates += len(ids & page_unique)
        ids.update(page_unique)
        pages_read += 1

        next_page = response["next_page"]
        if next_page is None or next_page in seen_pages:
            break

        seen_pages.add(next_page)
        page_number = next_page

    return found, ids, duplicates, records


def audit(area_id: str | None, sample_pages: int) -> None:
    with AreaClient() as area_client, HHClient() as hh_client:
        directory = AreaDirectory.load(
            area_client,
            area_id=area_id,
        )
        partitioner = AreaPartitioner(directory)

        if area_id is None:
            # Virtual global root: no area filter.
            parent = SearchRequest.initial()
            parent_label = "GLOBAL (virtual root)"
        else:
            parent = SearchRequest.initial().with_param("area", area_id)
            area = directory.get(area_id)
            parent_label = f"{area.name} [{area_id}]"

        parent_response = hh_client.get_vacancies(parent, page=0)

        parent_found, parent_ids, parent_duplicates, parent_records = (
            collect_sample(
                hh_client,
                parent,
                sample_pages,
                first_page=parent_response,
            )
        )

        child_requests = partitioner.child_requests(parent)

        print(f"\nParent area: {parent_label}")
        print(f"Parent found: {parent_found:,}")
        print(f"Direct children: {len(child_requests)}")
        print(f"Parent sample: {len(parent_ids):,} unique IDs")
        print(f"Parent pagination duplicates: {parent_duplicates}")

        # Keep the remainder of your existing audit logic here.
        child_union: set[str] = set()
        owners: dict[str, list[tuple[str,dict]]] = defaultdict(list)
        child_actual_total = 0
        child_samples = []

        for index, child_request in enumerate(child_requests, start=1):
            child_id = child_request.params["area"]
            child_area = directory.get(child_id)

            first_page = hh_client.get_vacancies(child_request, page=0)
            actual_found, ids, duplicates, records = collect_sample(
                hh_client,
                child_request,
                sample_pages,
                first_page=first_page,
            )

            child_actual_total += actual_found
            child_union.update(ids)

            label = f"{child_area.name} [{child_id}]"
            child_samples.append((label, ids))

            for vacancy_id in ids:
                owners[vacancy_id].append((label, records[vacancy_id]))

            print(
                f"[{index:>3}/{len(child_requests)}] {label}: "
                f"found={actual_found:,}, "
                f"sample={len(ids):,}, "
                f"duplicates={duplicates}"
            )

        overlap_pairs = []

        for index, (label_a, ids_a) in enumerate(child_samples):
            for label_b, ids_b in child_samples[index + 1:]:
                shared = ids_a & ids_b
                if shared:
                    overlap_pairs.append((len(shared), label_a, label_b))

        overlap_pairs.sort(reverse=True)
        missing_parent_ids = parent_ids - child_union

        print("\n--- Direct-child summary ---")
        print(f"Parent found:                  {parent_found:,}")
        print(f"Sum of child found counts:     {child_actual_total:,}")
        print(f"Actual delta:                  {child_actual_total - parent_found:+,}")
        print(f"Unique child sample IDs:       {len(child_union):,}")
        print(f"Sibling overlap pairs:         {len(overlap_pairs):,}")
        print(f"Parent sample IDs not covered: {len(missing_parent_ids):,}")

        if overlap_pairs:
            print("\nLargest sibling overlaps:")
            for count, label_a, label_b in overlap_pairs[:20]:
                print(f"{count:>5}  {label_a}  <->  {label_b}")

        if missing_parent_ids:
            print("\nUncovered parent vacancies:")
            for vacancy_id in sorted(missing_parent_ids)[:30]:
                print(vacancy_id, parent_records.get(vacancy_id))

        overlapping_ids = [
            (vacancy_id, matches)
            for vacancy_id, matches in owners.items()
            if len(matches) > 1
        ]

        if overlapping_ids:
            print("\nOverlapping vacancy examples:")
            for vacancy_id, matches in overlapping_ids:
                print(f"\nVacancy: {vacancy_id}")
                for label, record in matches:
                    print(f"  {label}: {record}")

        for vacancy_id, matches in owners.items():
            if len(matches) < 2:
                continue

            print(f"\nVacancy {vacancy_id}")
            for area_label, record in matches:
                area = record.get("area") or {}
                print(
                    f"  Query: {area_label}; "
                    f"actual area: {area.get('@id')}; "
                    f"path: {area.get('path')}"
                )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--area",
        default=None,
        help="Area ID to audit. Omit for the global root.",
    )
    parser.add_argument(
        "--sample-pages",
        type=int,
        default=20,
    )
    args = parser.parse_args()

    if args.sample_pages < 1:
        parser.error("--sample-pages must be at least 1")

    audit(args.area, args.sample_pages)


if __name__ == "__main__":
    main()