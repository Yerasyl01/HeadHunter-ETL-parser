from __future__ import annotations
import httpx
from urllib.parse import quote
from config import settings
from exceptions.api import HHAPIError
from models.area import Area

class AreaClient:
    BASE_URL = "https://api.hh.ru"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._owns_client = client is None
        self._client = client or httpx.Client(
            base_url=self.BASE_URL,
            timeout=settings.request_timeout,
            headers={
                "User-Agent": settings.user_agent,
                "Accept": "application/json",
            },
        )

    def __enter__(self) -> AreaClient:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def get_areas(self, area_id: str | int | None = None) -> tuple[Area, ...]:
        path = "/areas" if area_id is None else f"/areas/{quote(str(area_id), safe='')}"

        try:
            response = self._client.get(path)
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as exc:
            raise HHAPIError(
                f"GET {path} failed: status={exc.response.status_code}; "
                f"body={exc.response.text[:300]!r}",
                response=exc.response,
            ) from exc
        except httpx.HTTPError as exc:
            raise HHAPIError(f"GET {path} failed: {exc}") from exc
        except ValueError as exc:
            raise HHAPIError(f"GET {path} returned invalid JSON") from exc

        if area_id is None:
            if not isinstance(payload, list):
                raise HHAPIError("GET /areas returned an invalid payload: expected a list")
            raw_areas = payload
        else:
            if not isinstance(payload, dict):
                raise HHAPIError(f"GET {path} returned an invalid payload: expected an object")
            raw_areas = [payload]

        try:
            areas = tuple(Area.from_payload(item) for item in raw_areas)
        except (TypeError, ValueError) as exc:
            raise HHAPIError(f"GET {path} returned an invalid area tree: {exc}") from exc

        if area_id is not None and (len(areas) != 1 or areas[0].id != str(area_id)):
            raise HHAPIError(
                f"GET {path} returned an unexpected area: "
                f"{[area.id for area in areas]!r}"
            )

        return areas

    def get_area(self, area_id: str | int) -> Area:
        return self.get_areas(area_id)[0]
