from typing import Protocol
from models.types import Vacancy, QueueClosed

class VacancyQueue(Protocol):
    def push(self, vacancy: Vacancy) -> None:
        ...
    def pop(self, block: bool = False) -> Vacancy | QueueClosed | None:
        ...
    def close(self, worker_count: int = 1) -> None:
        ...
