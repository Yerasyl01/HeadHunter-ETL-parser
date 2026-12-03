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


def make_planner(responses: dict[tuple[tuple[str, str], ...], dict]) -> SearchPlanner:
    client = Mock()

    def get_vacancies(request: SearchRequest, page: int) -> dict:
        key = tuple(sorted(request.params.items()))
        return responses[key]

    client.get_vacancies.side_effect = get_vacancies
    return SearchPlanner(client)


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

    assert [(request.params["experience"], found) for request, found in planned] == [
        ("a", 1001),
        ("b", 1500),
    ]
    assert planner.planned_found == 2501


def test_discards_incomplete_candidate_and_tries_next_cluster() -> None:
    responses = {
        request_key(**BASE): page(2501, {
            "experience": {
                "a": group("a", 1000),
                "b": group("b", 1501),
            },
            "employment_form": {
                "full": group("FULL", 1200),
                "part": group("PART", 1301),
            },
        }),
        request_key(**(BASE | {"experience": "a"})): page(1000),
        request_key(**(BASE | {"experience": "b"})): page(1400),
        request_key(**(BASE | {"employment_form": "FULL"})): page(1200),
        request_key(**(BASE | {"employment_form": "PART"})): page(1301),
    }
    planner = make_planner(responses)

    planned = list(planner.plan())

    assert all("employment_form" in request.params for request, _ in planned)
    assert sum(found for _, found in planned) == 2501


def test_rejects_parent_with_no_complete_partition() -> None:
    responses = {
        request_key(**BASE): page(2501, {
            "experience": {
                "a": group("a", 1000),
                "b": group("b", 1501),
            },
        }),
        request_key(**(BASE | {"experience": "a"})): page(1000),
        request_key(**(BASE | {"experience": "b"})): page(1400),
    }
    planner = make_planner(responses)

    with pytest.raises(SearchDeadEndError):
        list(planner.plan())

    assert planner.planned_found == 0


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
