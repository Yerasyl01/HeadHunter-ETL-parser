
def normalize(doc: dict) -> dict:
    """Project a raw HH vacancy into a stable Bronze representation."""

    publication = doc.get("publicationTime") or {}
    company = doc.get("company") or {}
    compensation = doc.get("compensation") or {}
    area = doc.get("area") or {}
    address = doc.get("address") or {}
    marker = address.get("marker") or {}

    vacancy_properties = doc.get("vacancyProperties") or {}
    calculated_states = vacancy_properties.get("calculatedStates") or {}
    hh = calculated_states.get("HH") or {}

    schedules = doc.get("workScheduleByDays") or []
    hours = doc.get("workingHours") or []

    # Flatten HH's nested professional-role representation.
    professional_role_ids = []
    for group in doc.get("professionalRoleIds") or []:
        if not isinstance(group, dict):
            continue
        role_ids = group.get("professionalRoleId") or []
        if isinstance(role_ids, int):
            role_ids = [role_ids]
        professional_role_ids.extend(
            role_id for role_id in role_ids
            if isinstance(role_id, int)
        )

    return {
        # Vacancy
        "vacancyId": doc.get("vacancyId"),
        "name": doc.get("name"),
        "scrapedAt": doc.get("scrapedAt"),
        "publicationTime": {
            "@timestamp": publication.get("@timestamp"),
            "$": publication.get("$"),
        },
        "totalResponsesCount": doc.get("totalResponsesCount"),

        # Professional roles
        "professionalRoleIds": professional_role_ids,

        # Company
        "company": {
            "id": company.get("id"),
            "name": company.get("name"),
            "companySiteUrl": company.get("companySiteUrl"),
            "@trusted": company.get("@trusted"),
            "accreditedITEmployer": company.get("accreditedITEmployer"),
        },

        # Compensation
        "compensation": {
            "from": compensation.get("from"),
            "to": compensation.get("to"),
            "currencyCode": compensation.get("currencyCode"),
            "gross": compensation.get("gross"),
            "mode": compensation.get("mode"),
            "frequency": compensation.get("frequency"),
        },

        # Location
        "area": {
            "@id": area.get("@id"),
            "name": area.get("name"),
        },
        "address": {
            "city": address.get("city"),
            "street": address.get("street"),
            "building": address.get("building"),
            "marker": {
                "@lat": marker.get("@lat"),
                "@lng": marker.get("@lng"),
            },
        },

        # Employment
        "@workSchedule": doc.get("@workSchedule"),
        "workScheduleByDays": [
            {
                "workScheduleByDaysElement":
                    schedules[0].get("workScheduleByDaysElement") or []
            }
        ] if schedules and isinstance(schedules[0], dict) else [
            {"workScheduleByDaysElement": []}
        ],
        "workingHours": [
            {
                "workingHoursElement":
                    hours[0].get("workingHoursElement") or []
            }
        ] if hours and isinstance(hours[0], dict) else [
            {"workingHoursElement": []}
        ],
        "workExperience": doc.get("workExperience"),
        "employmentForm": doc.get("employmentForm"),
        "vacancyProperties": {
            "calculatedStates": {
                "HH": {
                    "premium": hh.get("premium"),
                }
            }
        },
    }
