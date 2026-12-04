import logging
from datetime import datetime, timezone
from typing import Protocol

from api.hh_client import HHClient
from bs4 import BeautifulSoup
from db.mongo import MongoManager

logger = logging.getLogger(__name__)


class EmployerProfileClient(Protocol):
    def get_employer_html(self, employer_id: int | str) -> str:
        ...


def parse_employer_industries(html: str) -> list[str]:
    """Extract displayed industry labels from an HH employer profile."""
    soup = BeautifulSoup(html, "html.parser")
    section = soup.select_one('[data-qa="company-info-industries"]')
    if section is None:
        return []

    industries: list[str] = []
    for cell in section.select('[data-qa="cell"]'):
        text_nodes = cell.select('[data-qa="cell-text-content"]')
        if not text_nodes:
            continue
        # The first text cell contains the industry; the following cell
        # describes its classification (for example, "Career fields").
        name = text_nodes[0].get_text(" ", strip=True)
        if name and name not in industries:
            industries.append(name)
    return industries


class EmployerIndustryEnricher:
    def __init__(
        self,
        client: EmployerProfileClient,
        mongodb: MongoManager,
    ) -> None:
        self._client = client
        self._employers = mongodb.employers

    def run(self) -> tuple[int, int, int]:
        """Enrich distinct Bronze employers; return (seen, enriched, failed)."""
        employer_ids = self._employers.database["hh_raw_vacancies"].distinct(
            "company.id",
            {"company.id": {"$ne": None}},
        )
        enriched = failed = 0

        for employer_id in employer_ids:
            employer_id = str(employer_id)
            existing = self._employers.find_one({
                "_id": employer_id,
                "enrichmentStatus": "complete",
            })
            if existing is not None:
                continue

            try:
                html = self._client.get_employer_html(employer_id)
                industries = parse_employer_industries(html)
                document = {
                    "_id": employer_id,
                    "industries": industries,
                    "enrichmentStatus": "complete",
                    "industrySource": "employer_profile_html",
                    "scrapedAt": datetime.now(timezone.utc),
                }
                self._employers.replace_one(
                    {"_id": employer_id},
                    document,
                    upsert=True,
                )
                enriched += 1
                logger.info(
                    "Enriched employer %s: industries=%s",
                    employer_id,
                    industries,
                )
            except Exception:
                failed += 1
                logger.exception("Failed to enrich employer %s", employer_id)

        logger.info(
            "Employer enrichment: seen=%d enriched=%d failed=%d",
            len(employer_ids),
            enriched,
            failed,
        )
        return len(employer_ids), enriched, failed
