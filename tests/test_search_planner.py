from unittest.mock import Mock

import pytest

from exceptions.etl import SearchDeadEndError
from models.search import SearchRequest
from producer.search_planner import SearchPlanner


def page(found: int, groups: dict | None = None) -> dict:
    return {
        "found": found,
        "search_clusters": {
            name: {"groups": values}
            for name, values in (groups or {}).items()
        },
    }


def group(group_id: str, count: int, query: str | None = None) -> dict:
    value = {
        "id": group_id,
        "title": group_id,
        "count": count,
        "order": 1,
    }
    if query is not None:
        value["query"] = query
    return value


def make_planner(
    responses: dict[tuple[tuple[str, str], ...], dict],
    area_children: dict[
        tuple[tuple[str, str], ...],
        list[SearchRequest],
    ] | None = None,
) -> SearchPlanner:
    client = Mock()

    def get_vacancies(request: SearchRequest, page: int) -> dict:
        key = tuple(sorted(request.params.items()))
        return responses[key]

    client.get_vacancies.side_effect = get_vacancies

    area_partitioner = Mock()
    area_partitioner.child_requests.side_effect = (
        lambda request: (area_children or {}).get(
            tuple(sorted(request.params.items())),
            [],
        )
    )

    return SearchPlanner(client, area_partitioner)


def request_key(**params: str) -> tuple[tuple[str, str], ...]:
    return tuple(sorted(params.items()))


BASE = {"ored_clusters": "true", "items_on_page": "100"}


def test_plans_all_groups_and_uses_actual_child_counts() -> None:
    responses = {
        request_key(**BASE): page(2501, {
            "experience": {
                "a": group("a", 1000),
                "b": group("b", 1501),
            },
        }),
        request_key(**(BASE | {"experience": "a"})): page(1001),
        request_key(**(BASE | {"experience": "b"})): page(1500),
    }
    planner = make_planner(responses)

    planned = list(planner.plan())

    assert [
        (request.params["experience"], found)
        for request, found in planned
    ] == [
        ("a", 1001),
        ("b", 1500),
    ]


def test_discards_incomplete_candidate_and_tries_next_trusted_partition() -> None:
    responses = {
        request_key(**BASE): page(2501, {
            "experience": {
                "a": group("a", 1000),
                "b": group("b", 1501),
            },
            "professional_role": {
                "full": group("FULL", 1600),
                "part": group("PART", 901),
            },
        }),
        request_key(**(BASE | {"experience": "a"})): page(1000),
        request_key(**(BASE | {"experience": "b"})): page(2100),
        request_key(**(BASE | {"professional_role": "FULL"})): page(1200),
        request_key(**(BASE | {"professional_role": "PART"})): page(1301),
    }
    planner = make_planner(responses)

    planned = list(planner.plan())

    assert all(
        "professional_role" in request.params
        for request, _ in planned
    )
    assert sum(found for _, found in planned) == 2501


def test_ignores_untrusted_partition_dimensions() -> None:
    responses = {
        request_key(**BASE): page(2501, {
            "employment_form": {
                "full": group("FULL", 1600),
                "part": group("PART", 901),
            },
        }),
    }
    planner = make_planner(responses)

    with pytest.raises(SearchDeadEndError):
        list(planner.plan())

    planner._client.get_vacancies.assert_called_once()


def test_rejects_parent_with_no_complete_partition() -> None:
    responses = {
        request_key(**BASE): page(2501, {
            "experience": {
                "a": group("a", 1000),
                "b": group("b", 1501),
            },
        }),
        request_key(**(BASE | {"experience": "a"})): page(1000),
        request_key(**(BASE | {"experience": "b"})): page(2100),
    }
    planner = make_planner(responses)

    with pytest.raises(SearchDeadEndError):
        list(planner.plan())



def test_rejects_leaf_that_exceeds_limit_even_if_facet_count_does_not() -> None:
    responses = {
        request_key(**BASE): page(2501, {
            "experience": {
                "a": group("a", 1999),
                "b": group("b", 502),
            },
        }),
        request_key(**(BASE | {"experience": "a"})): page(2001),
        request_key(**(BASE | {"experience": "b"})): page(500),
    }
    planner = make_planner(responses)

    with pytest.raises(SearchDeadEndError):
        list(planner.plan())



def test_rejects_partition_with_inconsistent_facet_total_before_recursing() -> None:
    responses = {
        request_key(**BASE): page(2501, {
            "experience": {
                "a": group("a", 1000),
                "b": group("b", 1500),
            },
        }),
    }
    planner = make_planner(responses)

    with pytest.raises(SearchDeadEndError):
        list(planner.plan())

    planner._client.get_vacancies.assert_called_once()

def test_prefers_experience_then_splits_large_group_by_professional_role() -> None:
    responses = {
        request_key(**BASE): page(4001, {
            "experience": {
                "no": group("noExperience", 3000),
                "some": group("between1And3", 1001),
            },
            "professional_role": {
                "role_a": group("ROLE_A", 2000),
                "role_b": group("ROLE_B", 2001),
            },
        }),
        request_key(**(BASE | {"experience": "noExperience"})): page(3000, {
            "professional_role": {
                "role_a": group("ROLE_A", 1400),
                "role_b": group("ROLE_B", 1600),
            },
        }),
        request_key(**(BASE | {"experience": "between1And3"})): page(1001),
        request_key(**(BASE | {
            "experience": "noExperience",
            "professional_role": "ROLE_A",
        })): page(1400),
        request_key(**(BASE | {
            "experience": "noExperience",
            "professional_role": "ROLE_B",
        })): page(1600),
    }
    planner = make_planner(responses)

    planned = list(planner.plan())

    assert len(planned) == 3
    assert all("experience" in request.params for request, _ in planned)
    assert sum(found for _, found in planned) == 4001

    some_experience = next(
        (request, found)
        for request, found in planned
        if request.params["experience"] == "between1And3"
    )
    assert some_experience[1] == 1001
    assert "professional_role" not in some_experience[0].params

    no_experience_leaves = [
        (request, found)
        for request, found in planned
        if request.params["experience"] == "noExperience"
    ]
    assert len(no_experience_leaves) == 2
    assert all(
        "professional_role" in request.params
        for request, _ in no_experience_leaves
    )

def test_uses_area_partition_when_no_trusted_facets_exist() -> None:
    root = SearchRequest.initial()
    area_a = root.with_param("area", "113")
    area_b = root.with_param("area", "40")

    responses = {
        request_key(**BASE): page(2501, {
            "employment_form": {
                "full": group("FULL", 1600),
                "part": group("PART", 901),
            },
        }),
        request_key(**(BASE | {"area": "113"})): page(1600),
        request_key(**(BASE | {"area": "40"})): page(1500),
    }
    area_children = {
        request_key(**BASE): [area_a, area_b],
    }
    planner = make_planner(responses, area_children)

    planned = list(planner.plan())

    assert [
        (request.params["area"], found)
        for request, found in planned
    ] == [
        ("113", 1600),
        ("40", 1500),
    ]

def test_recursively_partitions_oversized_area() -> None:
    root = SearchRequest.initial()
    area_a = root.with_param("area", "113")
    area_b = root.with_param("area", "40")
    area_a1 = area_a.with_param("area", "1")
    area_a2 = area_a.with_param("area", "2")

    responses = {
        request_key(**BASE): page(3000),
        request_key(**(BASE | {"area": "113"})): page(2501),
        request_key(**(BASE | {"area": "40"})): page(500),
        request_key(**(BASE | {"area": "113", "area": "1"})): page(1200),
        request_key(**(BASE | {"area": "113", "area": "2"})): page(1301),
    }
    area_children = {
        request_key(**BASE): [area_a, area_b],
        request_key(**{"ored_clusters": "true", "items_on_page": "100", "area": "113"}): [
            area_a1,
            area_a2,
        ],
    }
    planner = make_planner(responses, area_children)

    planned = list(planner.plan())

    assert [
        (request.params.get("area"), found)
        for request, found in planned
    ] == [
        ("1", 1200),
        ("2", 1301),
        ("40", 500),
    ]

def test_rejects_oversized_area_without_children() -> None:
    responses = {
        request_key(**BASE): page(2501),
    }
    planner = make_planner(responses)

    with pytest.raises(SearchDeadEndError):
        list(planner.plan())

def test_falls_back_to_area_after_facet_partition_fails() -> None:
    root = SearchRequest.initial()
    area_a = root.with_param("area", "113")
    area_b = root.with_param("area", "40")

    responses = {
        request_key(**BASE): page(2501, {
            "experience": {
                "a": group("a", 1000),
                "b": group("b", 1501),
            },
        }),
        request_key(**(BASE | {"experience": "a"})): page(1000),
        request_key(**(BASE | {"experience": "b"})): page(2100),
        request_key(**(BASE | {"area": "113"})): page(1200),
        request_key(**(BASE | {"area": "40"})): page(1500),
    }
    area_children = {
        request_key(**BASE): [area_a, area_b],
    }
    planner = make_planner(responses, area_children)

    planned = list(planner.plan())

    assert [
        (request.params.get("area"), found)
        for request, found in planned
    ] == [
        ("113", 1200),
        ("40", 1500),
    ]