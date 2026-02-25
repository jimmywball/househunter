"""Application configuration loaded from environment variables."""

from pydantic_settings import BaseSettings
from pydantic import field_validator
from typing import Optional


class Settings(BaseSettings):
    # Anthropic
    anthropic_api_key: str = ""

    # Database
    database_url: str = "sqlite+aiosqlite:///./househunter.db"

    # Email
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    alert_from_email: str = "alerts@househunter.app"

    # App
    app_secret_key: str = "dev-secret-change-in-production"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    app_debug: bool = True

    # Scraper
    scrape_interval_hours: int = 6
    request_delay_seconds: float = 2.0
    respect_robots_txt: bool = True

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
