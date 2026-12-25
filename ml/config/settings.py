"""
Configuration settings for the ML batch prediction pipeline.
Loads from .env file with sensible defaults.
Reuses the root project's MongoDB database (hh_etl) and collections.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from the ML package directory (falls back to root .env)
env_path = Path(__file__).parent.parent / '.env'
load_dotenv(env_path)


class Settings:
    """Application settings loaded from environment variables."""

    # MongoDB - reuses the same database as the bronze ETL pipeline
    MONGO_URI: str = os.getenv('MONGO_URI', 'mongodb://localhost:27017/')
    DB_NAME: str = os.getenv('MONGO_DATABASE', 'hh_etl')

    # Collections (mapped to task requirements)
    # Task requires: input_data, predictions tables
    # We use MongoDB collections backed by the bronze layer:
    VACANCIES_COLLECTION: str = os.getenv('VACANCIES_COLLECTION', 'hh_raw_vacancies')
    INDUSTRIES_COLLECTION: str = os.getenv('INDUSTRIES_COLLECTION', 'hh_employer_industries')
    PREDICTIONS_COLLECTION: str = os.getenv('PREDICTIONS_COLLECTION', 'hh_response_predictions')

    # Model
    MODEL_PATH: str = os.getenv('MODEL_PATH', 'ml/models/response_model.joblib')
    MODEL_DIR: str = os.getenv('MODEL_DIR', 'ml/models')

    # Batch Processing
    BATCH_SIZE: int = int(os.getenv('BATCH_SIZE', '1000'))

    # Scheduler
    SCHEDULE_INTERVAL_MINUTES: int = int(os.getenv('SCHEDULE_INTERVAL_MINUTES', '5'))

    # Logging
    LOG_LEVEL: str = os.getenv('LOG_LEVEL', 'INFO')
    LOG_FILE: str = os.getenv('LOG_FILE', 'scheduler.log')

    # Paths
    BASE_DIR: Path = Path(__file__).parent.parent
    DATA_DIR: Path = BASE_DIR / 'data'
    MODELS_DIR: Path = BASE_DIR / 'ml' / 'models'
    NOTEBOOKS_DIR: Path = BASE_DIR / 'ml' / 'notebooks'
    SRC_DIR: Path = BASE_DIR / 'ml' / 'src'
    LOGS_DIR: Path = BASE_DIR / 'ml' / 'logs'

    @classmethod
    def ensure_dirs(cls):
        """Create necessary directories."""
        for dir_path in [cls.MODELS_DIR, cls.DATA_DIR, cls.NOTEBOOKS_DIR, cls.LOGS_DIR]:
            dir_path.mkdir(parents=True, exist_ok=True)


# Global settings instance
settings = Settings()
settings.ensure_dirs()
