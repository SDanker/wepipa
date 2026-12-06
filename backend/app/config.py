from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

API_VERSION = "1"
SERVER_VERSION = "0.1.0"
DAY = 86400


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    app_name: str = "We Pipa"
    public_base_url: str = "http://localhost:8200"
    app_timezone: str = "America/Santiago"

    database_url: str = "postgresql+asyncpg://transfer:transfer@postgres:5432/transfer"
    redis_url: str = "redis://redis:6379/0"
    secret_key: str = Field(min_length=32)
    # Clave raíz del cifrado en reposo (archivos y secretos de la BD). Si falta se deriva de SECRET_KEY.
    # Respáldela aparte de la base de datos: sin ella los archivos y secretos TOTP cifrados no se recuperan.
    data_encryption_key: str | None = Field(default=None, min_length=32)
    encrypt_files: bool = True

    # Almacenamiento
    storage_container_path: str = "/data/transfers"
    max_storage_bytes: int = 2_000_000_000_000
    min_free_disk_bytes: int = 5_000_000_000
    require_storage_marker: bool = True
    x_accel_enabled: bool = False

    # Límites
    max_file_bytes: int = 50 * 1024**3
    max_transfer_bytes: int = 100 * 1024**3
    max_files_per_transfer: int = 5000
    chunk_max_bytes: int = 64 * 1024**2

    # Vencimiento
    default_expiration_days: int = 7
    max_expiration_days: int = 30
    allowed_expirations: str = "3600,21600,43200,86400,259200,604800,1209600,1814400,2592000"
    cleanup_interval_seconds: int = 60
    incomplete_upload_ttl_hours: int = 24
    orphan_grace_minutes: int = 60
    record_retention_days: int = 90  # metadatos de transferencias ya eliminadas y auditoría

    # Sesiones
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    download_token_minutes: int = 120

    # Política inicial
    registration_mode: str = "closed"  # open | closed
    allow_guest_uploads: bool = False
    admin_email: str | None = None
    admin_password: str | None = None

    # SMTP (si smtp_host está vacío los correos quedan en cola)
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "We Pipa <no-reply@localhost>"
    smtp_starttls: bool = True
    require_email_verification: bool = False

    # APNs (clave .p8 montada como archivo; nunca en Git)
    apns_key_path: str | None = None
    apns_key_id: str | None = None
    apns_team_id: str | None = None
    apns_bundle_id: str | None = None
    # Telegram (opcional, solo alertas de administración)
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    # Antivirus (opcional)
    clamav_enabled: bool = False
    clamav_host: str = "clamav"
    clamav_port: int = 3310
    # Webhooks
    webhook_allow_private: bool = False
    notifier_interval_seconds: int = 5
    expiring_notice_max_seconds: int = 86400

    # iOS: Universal Links (apple-app-site-association)
    apple_team_id: str | None = None
    ios_bundle_ids: str = ""   # lista separada por comas: dev, staging, producción

    # Rate limiting (ventana en segundos)
    rate_limit_enabled: bool = True

    @property
    def allowed_expiration_list(self) -> list[int]:
        vals = sorted({int(x) for x in self.allowed_expirations.split(",") if x.strip()})
        cap = self.max_expiration_days * DAY
        return [v for v in vals if 0 < v <= cap]


@lru_cache
def get_settings() -> Settings:
    return Settings()
