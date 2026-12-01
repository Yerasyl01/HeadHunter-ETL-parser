from datetime import datetime, timezone
from db.mongo import MongoManager
from models.hh import HHVacancy

class HHVacancyLoader:
    def __init__(self, mongodb: MongoManager, scraped_at: datetime) -> None:
        if scraped_at.tzinfo is None or scraped_at.utcoffset() is None:
            raise ValueError("scraped_at must be timezone-aware")
        self._mongodb = mongodb
        self._scraped_at = scraped_at.astimezone(timezone.utc)

    def load(self, vacancy: HHVacancy) -> bool:
        document = {
            "_id": vacancy["vacancyId"],
            **vacancy,
            "scrapedAt": self._scraped_at,
        }
        result = self._mongodb.raw_vacancies.replace_one(
            {"_id": document["_id"]},
            document,
            upsert=True,
        )
        return result.upserted_id is None
