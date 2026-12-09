from pydantic import Field, PositiveInt, SecretStr, model_validator
from pydantic_settings import (
    BaseSettings,
    SettingsConfigDict,
)


class Settings(BaseSettings):
    database_url: str
    redis_url: str = "redis://127.0.0.1:6379/0"
    agent_database_url: SecretStr | None = None

    groq_api_key: SecretStr | None = None

    jwt_secret: SecretStr | None = Field(default=None, min_length=32)
    access_token_minutes: PositiveInt = 30
    guest_enabled: bool = False
    guest_token_minutes: int = Field(default=30, ge=1, le=1440)
    guest_daily_limit: int = Field(default=3, ge=1, le=3)
    guest_sessions_per_ip: PositiveInt = 5
    guest_submissions_per_ip: PositiveInt = 9
    guest_global_budget: PositiveInt = 30
    guest_cleanup_batch: int = Field(default=25, ge=1, le=500)
    guest_cleanup_seconds: PositiveInt = 600
    rate_window_seconds: PositiveInt = 60
    auth_rate_limit: PositiveInt = 10
    submission_rate_limit: PositiveInt = 10
    queue_ttl_seconds: PositiveInt = 900
    recovery_delay_seconds: PositiveInt = 300
    recovery_batch_size: PositiveInt = 20
    running_timeout_seconds: int = Field(default=300, gt=150)
    user_job_limit: PositiveInt = 3
    global_job_limit: PositiveInt = 50
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    groq_model: str = "openai/gpt-oss-120b"

    @model_validator(mode="after")
    def validate_queue_timing(self):
        if self.recovery_delay_seconds >= self.queue_ttl_seconds:
            raise ValueError("Recovery delay must be shorter than queue lifetime.")
        return self

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )


settings = Settings()
