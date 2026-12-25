# ML Components - Batch Prediction Pipeline

This directory contains the **batch prediction pipeline** for predicting the number of responses a job vacancy will receive on HeadHunter Kazakhstan (hh.kz). It is built on top of the **bronze layer** database (`hh_etl` in MongoDB) produced by the ETL parser.

The pipeline is integrated into the `HeadHunter-ETL-parser` project under the `ml/` package and satisfies the **Data & ML Components** requirements of the final exam.

---

## 📋 Data & ML Components — Exam Requirements Mapping

| Exam Requirement | Implementation | Location |
|------------------|----------------|----------|
| **Data sources and data collection** | MongoDB `hh_raw_vacancies` collection (bronze layer output from ETL parser) + `hh_employer_industries` enrichment | `ml/src/database.py` |
| **Data preprocessing & feature engineering** | 41 features engineered from raw vacancy documents (geography, industry, professional role, employment, compensation, work format, schedule, hours, vacancy properties, company, time) | `ml/src/features.py` |
| **Selected ML algorithms and justification** | XGBoost (production, best RMSLE), RandomForest (robust baseline), LightGBM (fast alternative), DummyRegressor (median baseline) | `ml/src/model.py` |
| **Evaluation metrics and reasoning** | MAE, RMSE, RMSLE — chosen for skewed count target; RMSLE primary for model selection | `ml/src/model.py` (`evaluate_model`) |

---

## 🏗️ Project Structure

```
ml/
├── .env                          # Environment configuration (shared DB with bronze ETL)
├── .env.example                  # Template for .env
├── train.py                      # CLI: Train model
├── predict.py                    # CLI: Run batch prediction
├── scheduler.py                  # CLI: Start scheduled predictions (APScheduler, 5 min)
│
├── config/
│   └── settings.py               # Centralized configuration (reuses root settings)
│
├── src/                          # Main ML package
│   ├── __init__.py
│   ├── database.py               # MongoDB operations (reads bronze, writes predictions)
│   ├── features.py               # Feature engineering (41 features)
│   ├── model.py                  # Model training, loading, inference, evaluation
│   └── pipeline.py               # Orchestration (training + batch prediction)
│
├── models/                       # Trained model artifacts (gitignored)
│   ├── response_model.joblib     # Model + preprocessor bundle
│   └── model_metadata.json       # Training metadata
│
├── data/                         # Data files (gitignored)
├── logs/                         # Runtime logs (gitignored)
└── notebooks/                    # Analysis notebooks (for humans)
```

---

## 📊 Data Sources and Data Collection

The pipeline uses the **bronze layer** MongoDB database `hh_etl` (the same database populated by the ETL parser):

| Collection | Role | Source |
|------------|------|--------|
| `hh_raw_vacancies` | `input_data` — raw vacancy documents with all HH API fields | Bronze ETL output (`bronze/pipeline.py`) |
| `hh_employer_industries` | Enrichment — employer industry classifications | Bronze employer enrichment (`bronze/employer_enrichment.py`) |
| `hh_response_predictions` | `predictions` — model outputs with metadata | ML pipeline output |

**Data flow:**
1. Bronze ETL scrapes vacancies from hh.kz → stores in `hh_raw_vacancies`
2. Bronze ETL enriches employer industries → stores in `hh_employer_industries`
3. ML pipeline reads vacancies + industries → engineers features → trains/predicts → stores predictions in `hh_response_predictions`

---

## 🔧 Data Preprocessing & Feature Engineering

**41 features** are engineered from raw vacancy documents across 11 categories:

| Category | Features |
|----------|----------|
| Geography | `area_id`, `area_name` |
| Industry | `industry_primary`, `num_industries` (from `hh_employer_industries` enrichment) |
| Professional Role | `primary_role_id`, `num_roles` |
| Employment | `employment_type`, `employment_form`, `work_experience_encoded` |
| Compensation | `salary_from`, `salary_to`, `salary_currency`, `salary_gross`, `salary_mode`, `salary_frequency`, `has_salary` |
| Work Format | `is_remote`, `is_on_site`, `is_field_work` |
| Schedule | `primary_schedule` |
| Hours | `min_hours`, `max_hours`, `has_flexible` |
| Vacancy Properties | `is_premium`, `has_ai_assistant`, `has_neuro_*`, `has_search_*`, `has_auto_renewal`, `is_standard*`, `num_properties` |
| Company | `company_trusted`, `company_category`, `company_country_id`, `company_accredited_it`, `company_org_form_id` |
| Time | `vacancy_age_days` (critical — days since publication) |

**Preprocessing steps:**
1. Missing numeric values filled with median
2. Missing categorical values filled with `'unknown'`
3. Categorical features label-encoded (with unseen-category handling at inference)
4. Numeric features standardized with `StandardScaler`
5. Target variable log-transformed (`log1p`) to handle skewed count distribution

The same `engineer_features()` function is used for both training and inference, ensuring feature consistency.

---

## 🤖 Selected ML Algorithms and Justification

Four models are compared during training; the best (by RMSLE) is selected for production:

| Model | Justification |
|-------|---------------|
| **XGBoost** ⭐ (production) | Gradient boosting with histogram-based tree method; handles skewed count targets natively; best validation RMSLE (1.2205 in benchmarks); early stopping prevents overfitting |
| **RandomForest** | Bagging ensemble; robust to outliers and overfitting; provides feature importance for interpretability; good baseline when boosting underperforms |
| **LightGBM** | Leaf-wise growth; faster training than XGBoost on large datasets; strong alternative with competitive accuracy |
| **DummyRegressor (median)** | Naive baseline that always predicts the median; measures actual lift from learned models |

**Why XGBoost for production:**
- Vacancy response counts are **right-skewed** (few vacancies get many responses)
- XGBoost's `tree_method='hist'` with `eval_metric='rmse'` and `early_stopping_rounds` handles this well
- Log-transformed target (`log1p`) + exponential inverse (`expm1`) ensures non-negative predictions and emphasizes relative error

---

## 📈 Evaluation Metrics and Reasoning

| Metric | Formula | Reasoning |
|--------|---------|-----------|
| **MAE** | `\frac{1}{n}\sum\|y_i - \hat{y}_i\|` | Interpretable in the same unit as the target (number of responses); easy to explain to stakeholders |
| **RMSE** | `\sqrt{\frac{1}{n}\sum(y_i - \hat{y}_i)^2}` | Penalizes large errors more heavily; important because under-predicting high-response vacancies is costly |
| **RMSLE** | `\sqrt{\frac{1}{n}\sum(\log(1+y_i) - \log(1+\hat{y}_i))^2}` | **Primary metric for model selection** — appropriate for skewed count distributions where relative error matters more than absolute error |

**Target transformation:** `log1p(y)` is used during training, with `expm1` applied to predictions to return to the original scale. This ensures all predictions are non-negative and the model optimizes for relative accuracy on the long tail of high-response vacancies.

---

## 🚀 Quick Start

### Prerequisites
- Python 3.10+
- MongoDB running on `localhost:27017` (same instance as bronze ETL)
- Virtual environment activated

### 1. Setup
```bash
# From the project root
.venv\Scripts\Activate.ps1  # Windows PowerShell
pip install -r requirements.txt
```

### 2. Ensure Bronze Data is Available
Run the ETL parser first to populate `hh_raw_vacancies` and `hh_employer_industries`:
```bash
python main.py
```

### 3. Train Model
```bash
python ml/train.py
```

### 4. Run Batch Prediction
```bash
python ml/predict.py
```

### 5. Start Production Scheduler (every 5 minutes)
```bash
python ml/scheduler.py
```

---

## 🔄 Pipeline Flow

```
┌─────────────────┐
│  MongoDB        │
│  hh_raw_        │
│  vacancies      │ (bronze layer)
└────────┬────────┘
         │
         ▼
┌─────────────────┐     ┌──────────────────┐
│  Feature        │────▶│  Engineer 41     │
│  Engineering    │     │  Features        │
└────────┬────────┘     └────────┬─────────┘
         │                       │
         ▼                       ▼
┌─────────────────┐     ┌──────────────────┐
│  MongoDB        │     │  Model           │
│  hh_employer_   │     │  Inference       │
│  industries     │     │  (XGBoost)       │
└────────┬────────┘     └────────┬─────────┘
         │                       │
         └───────────┬───────────┘
                     ▼
         ┌─────────────────────┐
         │  MongoDB            │
         │  hh_response_       │
         │  predictions        │
         └─────────────────────┘
                     │
                     ▼
         ┌─────────────────────┐
         │  APScheduler        │
         │  (every 5 min)      │
         └─────────────────────┘
```

---

## 📦 Deployment

The ML pipeline is part of the main `HeadHunter-ETL-parser` project. It reuses the root `.env`, `requirements.txt`, and `.venv`. The `docker-compose.yml` at the project root already includes MongoDB (shared with the bronze ETL).

For Docker deployment of just the ML pipeline, see the original `batch-prediction-pipeline/Dockerfile` and `docker-compose.yml` which have been integrated into the project structure.

---

## 🧪 Benchmark Results (from development)

| Model | MAE | RMSE | RMSLE |
|-------|-----|------|-------|
| DummyRegressor (median) | 68.02 | 135.91 | 1.5657 |
| RandomForest | 58.48 | 120.17 | 1.2756 |
| **XGBoost** ⭐ | **55.72** | **113.70** | **1.2205** |
| LightGBM | 56.72 | 116.64 | 1.2345 |

**Production Metrics** (on 4,000+ predictions with actuals):
- MAE: 51.98
- RMSE: 150.09
- RMSLE: 1.0497
