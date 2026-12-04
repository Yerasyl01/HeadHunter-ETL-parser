from __future__ import annotations
from utils.area_directory import AreaDirectory
from models.search import SearchRequest

class AreaPartitionError(ValueError):
    pass

class AreaPartitioner:
    """Generate direct-child area requests; does not certify coverage/disjointness."""

    def __init__(self, directory: AreaDirectory) -> None:
        self._directory = directory

    def child_requests(self, request: SearchRequest) -> list[SearchRequest]:
        area_id = request.params.get("area")
        if area_id is None:
            if self._directory.scope_area_id is not None:
                raise AreaPartitionError(
                    "A scoped area directory cannot partition a global search"
                )
            children = self._directory.roots
        else:
            try:
                children = self._directory.children(area_id)
            except KeyError as exc:
                raise AreaPartitionError(str(exc)) from exc
        return [
            request.with_param("area", child.id)
            for child in children
        ]
