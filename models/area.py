from __future__ import annotations
from dataclasses import dataclass
from collections.abc import Mapping
from typing import Any

@dataclass(frozen=True, slots=True)
class Area:
    id: str
    parent_id: str | None
    name: str
    areas: tuple[Area, ...] = ()
    utc_offset: str | None = None
    lat: float | None = None
    lng: float | None = None

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> Area:
        area_id = payload.get("id")
        name = payload.get("name")
        parent_id = payload.get("parent_id")
        raw_areas = payload.get("areas", [])

        if not isinstance(area_id, (str, int)) or not str(area_id):
            raise ValueError(f"Invalid area id: {area_id!r}")
        if not isinstance(name, str) or not name:
            raise ValueError(f"Invalid area name for id={area_id!r}: {name!r}")
        if parent_id is not None and not isinstance(parent_id, (str, int)):
            raise ValueError(f"Invalid parent_id for area {area_id!r}: {parent_id!r}")
        if not isinstance(raw_areas, list):
            raise ValueError(f"Invalid child list for area {area_id!r}")

        children = tuple(
            cls.from_payload(child)
            for child in raw_areas
            if isinstance(child, Mapping)
        )
        if len(children) != len(raw_areas):
            raise ValueError(f"Invalid child node in area {area_id!r}")

        return cls(
            id=str(area_id),
            parent_id=None if parent_id is None else str(parent_id),
            name=name,
            areas=children,
            utc_offset=payload.get("utc_offset") if isinstance(payload.get("utc_offset"), str) else None,
            lat=_optional_float(payload.get("lat")),
            lng=_optional_float(payload.get("lng")),
        )


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Expected numeric coordinate, got {value!r}")
    return float(value)
