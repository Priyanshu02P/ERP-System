from pathlib import Path
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


_DEFAULT_ML_ARTIFACTS_DIR = str(Path(__file__).resolve().parents[2] / "ml_artifacts")


class Settings(BaseSettings):
    """Central application configuration, loaded from environment variables / .env file."""

    database_url: str = "postgresql+psycopg2://inventory:inventory@localhost:5432/inventory_db"
    visitor_database_url: Optional[str] = None
    debug: bool = True
    env: str = "dev"
    project_name: str = "Inventory Management System"
    api_v1_prefix: str = "/api/v1"

    # Authentication & sessions
    session_idle_ttl_minutes: int = 30
    session_abs_ttl_hours: int = 12
    admin_session_abs_ttl_hours: int = 8
    login_ip_throttle_per_min: int = 10
    cookie_secure: Optional[bool] = None

    # Bootstrap admin (Compose convenience; runs once when iam.users is empty)
    bootstrap_admin_username: Optional[str] = None
    bootstrap_admin_password: Optional[str] = None

    # Segregation of duties: strict | warn | off
    sod_enforcement: str = "strict"

    # Visitor sandbox configuration
    visitor_sandbox_source: str = "snapshot"  # snapshot | demo
    visitor_sandbox_idle_ttl_minutes: int = 60
    visitor_sandbox_hard_cap_hours: int = 8
    visitor_max_concurrent: int = 5
    visitor_sandbox_row_quota: int = 100_000
    visitor_account_default_days: int = 7
    visitor_account_max_days: int = 30
    visitor_rate_limit_per_min: int = 120

    # Analytics / Model Integration Layer (Spec P3)
    ml_provider: str = "replay"  # replay | live
    ml_artifacts_dir: str = _DEFAULT_ML_ARTIFACTS_DIR
    qc_ai_enforcement: str = "warn"  # off | warn | strict
    weld_pass_spot_check_rate: float = 0.10
    maint_alert_min_tier: str = "HIGH"
    maint_replay_max_step: int = 100
    insight_stale_days: int = 30

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def is_prod(self) -> bool:
        return self.env.lower() in {"prod", "production"}

    @property
    def session_cookie_name(self) -> str:
        return "__Host-erp_session" if self.is_prod else "erp_session"

    @property
    def use_secure_cookie(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.is_prod


settings = Settings()
