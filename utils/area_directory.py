from __future__ import annotations
from collections.abc import Iterable, Iterator
from api.area_client import AreaClient
from models.area import Area

class AreaDirectoryError(ValueError):
    pass

class AreaDirectory:
    """Indexed in-memory view of an HH area tree or subtree."""

    def __init__(
        self,
        roots: Iterable[Area],
        *,
        scope_area_id: str | int | None = None,
    ) -> None:
        self._roots = tuple(roots)
        self._scope_area_id = None if scope_area_id is None else str(scope_area_id)
        self._by_id: dict[str, Area] = {}
        self._index()

        if self._scope_area_id is not None:
            if len(self._roots) != 1 or self._roots[0].id != self._scope_area_id:
                raise AreaDirectoryError(
                    f"Expected subtree rooted at {self._scope_area_id!r}"
                )

    def _index(self) -> None:
        def visit(area: Area, expected_parent_id: str | None) -> None:
            if area.id in self._by_id:
                raise AreaDirectoryError(f"Duplicate area ID: {area.id}")
            if expected_parent_id is not None and area.parent_id != expected_parent_id:
                raise AreaDirectoryError(
                    f"Area {area.id} has parent_id={area.parent_id!r}; "
                    f"expected {expected_parent_id!r}"
                )
            self._by_id[area.id] = area
            for child in area.areas:
                visit(child, area.id)

        for root in self._roots:
            visit(root, None)

    @classmethod
    def load(
        cls,
        client: AreaClient,
        area_id: str | int | None = None,
    ) -> AreaDirectory:
        return cls(client.get_areas(area_id), scope_area_id=area_id)

    @property
    def roots(self) -> tuple[Area, ...]:
        return self._roots

    @property
    def scope_area_id(self) -> str | None:
        return self._scope_area_id

    def get(self, area_id: str | int) -> Area:
        key = str(area_id)
        try:
            return self._by_id[key]
        except KeyError as exc:
            raise KeyError(f"Area {key!r} is not present in this directory") from exc

    def children(self, area_id: str | int) -> tuple[Area, ...]:
        return self.get(area_id).areas

    def is_leaf(self, area_id: str | int) -> bool:
        return not self.children(area_id)

    def walk(self) -> Iterator[Area]:
        stack = list(reversed(self._roots))
        while stack:
            area = stack.pop()
            yield area
            stack.extend(reversed(area.areas))
