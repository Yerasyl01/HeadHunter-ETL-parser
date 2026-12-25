"""
ML Components - Vacancy Response Count Prediction.

This package contains the batch prediction pipeline built on top of the
bronze layer database (hh_etl). It provides:

- Data sources & collection: reads from MongoDB hh_raw_vacancies (bronze)
- Data preprocessing & feature engineering: 41 features engineered from raw vacancies
- ML algorithms: XGBoost (production), RandomForest, LightGBM, DummyRegressor baseline
- Evaluation metrics: MAE, RMSE, RMSLE with justification for skewed count targets
- Batch prediction & scheduling: APScheduler-based periodic predictions
"""

__version__ = "1.0.0"
__author__ = "HeadHunter-ETL-parser ML Team"
