import httpx
import pytest

from api.area_client import AreaClient
from models.area import Area
from models.search import SearchRequest
from producer.area_partitioner import AreaPartitionError, AreaPartitioner
from utils.area_directory import AreaDirectory, AreaDirectoryError


def payload():
    return [{
        "id": "40", "parent_id": None, "name": "Kazakhstan", "areas": [
            {"id": "160", "parent_id": "40", "name": "Almaty", "areas": []},
            {"id": "17951", "parent_id": "40", "name": "Abai", "areas": [
                {"id": "185", "parent_id": "17951", "name": "Semey", "areas": []},
            ]},
        ],
    }]


def test_area_client_loads_full_tree():
    def handler(request):
        assert request.url.path == "/areas"
        return httpx.Response(200, json=payload())

    raw_client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.hh.ru")
    with AreaClient(raw_client) as client:
        areas = client.get_areas()
    raw_client.close()

    assert areas[0].id == "40"
    assert areas[0].areas[0].id == "160"


def test_area_client_loads_subtree_as_single_root():
    def handler(request):
        assert request.url.path == "/areas/160"
        return httpx.Response(200, json=payload()[0]["areas"][0])

    raw_client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.hh.ru")
    client = AreaClient(raw_client)
    area = client.get_area("160")
    raw_client.close()

    assert area.id == "160"
    assert area.parent_id == "40"


def test_directory_indexes_nested_areas_and_detects_leaf():
    root = Area.from_payload(payload()[0])
    directory = AreaDirectory([root], scope_area_id="40")

    assert directory.get("185").name == "Semey"
    assert directory.children("17951")[0].id == "185"
    assert directory.is_leaf("160")
    assert not directory.is_leaf("40")


def test_directory_rejects_inconsistent_parent_ids():
    root = Area.from_payload({
        "id": "40", "parent_id": None, "name": "Kazakhstan",
        "areas": [{"id": "160", "parent_id": "wrong", "name": "Almaty", "areas": []}],
    })
    with pytest.raises(AreaDirectoryError):
        AreaDirectory([root])


def test_partitioner_uses_direct_children_and_preserves_filters():
    directory = AreaDirectory([Area.from_payload(payload()[0])], scope_area_id="40")
    partitioner = AreaPartitioner(directory)
    request = SearchRequest({"area": "40", "experience": "noExperience"})

    children = partitioner.child_requests(request)

    assert [child.params["area"] for child in children] == ["160", "17951"]
    assert all(child.params["experience"] == "noExperience" for child in children)


def test_partitioner_returns_no_children_for_geographic_leaf():
    directory = AreaDirectory([Area.from_payload(payload()[0])], scope_area_id="40")
    partitioner = AreaPartitioner(directory)

    assert partitioner.child_requests(SearchRequest({"area": "160"})) == []


def test_scoped_directory_cannot_partition_global_search():
    directory = AreaDirectory([Area.from_payload(payload()[0])], scope_area_id="40")
    partitioner = AreaPartitioner(directory)

    with pytest.raises(AreaPartitionError):
        partitioner.child_requests(SearchRequest({}))


def test_global_directory_partitions_global_search_by_roots():
    directory = AreaDirectory([Area.from_payload(payload()[0])])
    partitioner = AreaPartitioner(directory)

    children = partitioner.child_requests(SearchRequest({"items_on_page": "100"}))

    assert [child.params["area"] for child in children] == ["40"]
