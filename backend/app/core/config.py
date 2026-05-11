from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # App
    APP_ENV: str = "development"
    SECRET_KEY: str
    DEBUG: bool = True

    # Database
    DATABASE_URL: str

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # Africa's Talking
    AT_USERNAME: str = "sandbox"
    AT_API_KEY: str
    AT_SENDER_ID: str = "HALI"

    # GEE
    GEE_PROJECT: str = ""

    # External APIs
    WRA_API_KEY: str = ""
    TAHMO_API_KEY: str = ""
    TAHMO_API_SECRET: str = ""
    EARTHDATA_USERNAME: str = ""
    EARTHDATA_PASSWORD: str = ""
    OPEN_METEO_BASE_URL: str = "https://api.open-meteo.com/v1"

    # Alert settings
    ALERT_MIN_RISK_LEVEL: str = "MEDIUM"
    ALERT_RETRY_MAX: int = 3
    ALERT_RETRY_DELAY_SECONDS: int = 300

    # Scheduling
    GAUGE_INGEST_INTERVAL_MINUTES: int = 30
    RAINFALL_INGEST_INTERVAL_MINUTES: int = 60
    SOIL_MOISTURE_INTERVAL_HOURS: int = 6

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
