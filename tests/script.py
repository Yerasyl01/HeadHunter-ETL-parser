from api.hh_client import HHClient
from models.search import SearchRequest

request = SearchRequest.initial().with_params({
    "experience": "between1And3",
    "professional_role": "70",
    "area": "1",
})
with HHClient() as client:
    response = client.get_vacancies(request, page=0)

for name, cluster in response["search_clusters"].items():
    groups = cluster["groups"]
    enabled = [
        group for group in groups.values()
        if not group.get("disabled", False)
    ]
    known_counts = [
        group["count"]
        for group in enabled
        if isinstance(group.get("count"), int)
    ]
    missing_counts = sum(
        group.get("count") is None
        for group in enabled
    )

    print(
        name,
        "groups=", len(enabled),
        "total=", sum(known_counts),
        "largest=", max(known_counts, default=None),
        "missing_counts=", missing_counts,
    )