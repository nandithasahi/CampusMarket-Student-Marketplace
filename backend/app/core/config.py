from functools import lru_cache
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file="../.env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_env: str = "development"
    app_name: str = "CampusMarket API"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173"

    # Database
    database_url: str = "postgresql+psycopg://campus:campus_dev_password@localhost:5432/campus_market"

    # Auth & Security
    jwt_secret_key: str = "dev_only_insecure_secret_change_in_production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    email_verification_expire_hours: int = 24
    allowed_email_suffixes: str = ".edu,.ac.in,.edu.in"

    # Rate Limiting
    login_rate_limit_max_attempts: int = 5
    login_rate_limit_window_seconds: int = 60

    # Email
    email_provider: str = "mailpit"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    email_from: str = "noreply@campusmarket.local"
    brevo_api_key: str = ""
    frontend_base_url: str = "http://localhost:5173"

    # Object Storage (MinIO locally, AWS S3 / Cloudflare R2 in production)
    storage_provider: str = "minio"
    s3_endpoint_url: str | None = "http://localhost:9000"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_bucket_name: str = "campus-market-images"
    s3_region: str = "us-east-1"
    presign_expire_seconds: int = 600
    max_upload_bytes: int = 5 * 1024 * 1024  # 5 MB

    # AI / LLM (optional; app works with llm_provider="none")
    llm_provider: str = "none"  # none | gemini | ollama
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"
    llm_timeout_seconds: float = 8.0
    embeddings_enabled: bool = False
    embedding_model_name: str = "all-MiniLM-L6-v2"

    @field_validator("cors_origins")
    @classmethod
    def _strip_cors(cls, value: str) -> str:
        return value.strip()

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        cleaned = value.strip().strip('"').strip("'")
        if cleaned.startswith("postgres://"):
            return "postgresql+psycopg://" + cleaned[len("postgres://") :]
        if cleaned.startswith("postgresql://"):
            return "postgresql+psycopg://" + cleaned[len("postgresql://") :]
        return cleaned

    @property
    def cors_origin_list(self) -> list[str]:
        """Return CORS origins as a cleaned list."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def allowed_email_suffix_list(self) -> tuple[str, ...]:
        """Return lowercase college email domain suffixes."""
        return tuple(
            s.strip().lower() for s in self.allowed_email_suffixes.split(",") if s.strip()
        )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
