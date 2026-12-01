# Silver Dataset Schema

## Overview

The Silver layer contains normalized HeadHunter vacancy records prepared for exploratory data analysis and machine learning.

Each row represents one vacancy. Nested fields from the original vacancy documents are flattened into typed columns, while selected multi-value fields are preserved as lists.

## Schema

| Column | Data type | Description |
|---|---|---|
| `vacancy_id` | `Int64` | Unique HeadHunter vacancy identifier. |
| `title` | `String` | Vacancy title. |
| `professional_role_ids` | `List(Int64)` | Identifiers of professional roles associated with the vacancy. |
| `published_at` | `Datetime(us, UTC)` | Original vacancy publication timestamp. |
| `scraped_at` | `Datetime(us, UTC)` | Timestamp when the vacancy was collected by the ETL pipeline. |
| `responses_count` | `Int64` | Total number of responses received by the vacancy at collection time. |
| `company_id` | `Int64` | Employer identifier. |
| `company_name` | `String` | Employer name. |
| `company_site` | `String` | Employer website URL. |
| `company_trusted` | `Boolean` | Whether the employer has the trusted-employer indicator. |
| `company_accredited_it` | `Boolean` | Whether the employer has IT accreditation. |
| `salary_from` | `Int64` | Lower bound of the advertised salary range. |
| `salary_to` | `Int64` | Upper bound of the advertised salary range. |
| `salary_currency` | `String` | Salary currency code. |
| `salary_gross` | `Boolean` | Whether the advertised salary is gross (before taxes). |
| `salary_mode` | `String` | Salary calculation mode. |
| `salary_frequency` | `String` | Salary payment frequency. |
| `area_id` | `Int64` | HeadHunter area identifier. |
| `area_name` | `String` | HeadHunter area name. |
| `city` | `String` | City specified in the vacancy address. |
| `street` | `String` | Street specified in the vacancy address. |
| `building` | `String` | Building specified in the vacancy address. |
| `latitude` | `Float64` | Geographic latitude of the vacancy address. |
| `longitude` | `Float64` | Geographic longitude of the vacancy address. |
| `work_schedule` | `String` | Work schedule type. |
| `work_schedule_by_days` | `List(String)` | Work schedule details by days. |
| `working_hours` | `List(String)` | Working-hours information. |
| `work_experience` | `String` | Required work experience. |
| `employment_form` | `String` | Employment form. |
| `premium` | `Boolean` | Whether the vacancy has the premium indicator. |

## Timestamp and Vacancy Age

`published_at` represents the original publication time, while `scraped_at` represents the collection time.

Vacancy age can be derived during analysis:

\[
\text{vacancy\_age\_hours} =
\frac{\text{scraped\_at} - \text{published\_at}}{3600}
\]

This derived feature measures how long a vacancy had been published when it was collected.

## Research Target

`responses_count` is the primary target variable for the planned analysis.

It represents the total number of responses received by a vacancy at the time of collection. It can be used as a proxy for applicant interest or vacancy competition, but it does not directly measure applicant qualifications or hiring difficulty.

Because vacancies have different publication ages, `vacancy_age_hours` should be considered when analyzing or modeling response counts.