from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Banco e Redis
    database_url: str = "postgresql://postgres:postgres@localhost:54322/postgres"
    redis_url: str = "redis://localhost:6379/0"

    # Auth Supabase
    supabase_jwt_secret: str = ""
    allow_local_dev_auth: bool = False

    # CORS
    cors_origins: str = "http://localhost:3000"

    # Meta WhatsApp Cloud API
    meta_api_version: str = "v21.0"
    meta_access_token: str = ""
    meta_phone_number_id: str = ""
    meta_waba_id: str = ""
    meta_app_secret: str = "dev-webhook-secret"
    meta_webhook_verify_token: str = "kachan-crm-verify-token"

    # Trava de Produção (Sandbox vs. Produção)
    dry_run_mode: bool = True

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
