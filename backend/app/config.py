"""App configuration, loaded from environment variables (see .env.example at repo root)."""
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    riot_api_key: str = ""
    riot_platform: str = "na1"
    riot_region: str = "americas"

    database_url: str = "postgresql://localhost:5432/lol_matchbook"

    adapter_path: str = ""
    followup_model_path: str = ""

    backend_host: str = "127.0.0.1"  # localhost only, never 0.0.0.0
    backend_port: int = 8000

    class Config:
        env_file = "../.env"


settings = Settings()
