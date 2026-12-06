import datetime as dt
import uuid

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


TS = sa.DateTime(timezone=True)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(sa.String(320), unique=True, index=True)
    display_name: Mapped[str | None] = mapped_column(sa.String(200))
    password_hash: Mapped[str] = mapped_column(sa.String(300))
    role: Mapped[str] = mapped_column(sa.String(20), default="user")  # admin | user
    is_active: Mapped[bool] = mapped_column(sa.Boolean, default=True)
    email_verified: Mapped[bool] = mapped_column(sa.Boolean, default=False)
    quota_bytes: Mapped[int | None] = mapped_column(sa.BigInteger)  # None = sin cuota individual
    totp_secret: Mapped[str | None] = mapped_column(sa.String(255))  # cifrado (crypto.seal)
    totp_enabled: Mapped[bool] = mapped_column(sa.Boolean, default=False, server_default=sa.false())
    totp_last_step: Mapped[int | None] = mapped_column(sa.BigInteger)
    recovery_hashes: Mapped[list | None] = mapped_column(JSONB)
    notif_prefs: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


class AuthSession(Base):
    __tablename__ = "sessions"
    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), index=True)
    refresh_hash: Mapped[str] = mapped_column(sa.String(64))
    prev_refresh_hash: Mapped[str | None] = mapped_column(sa.String(64))
    device_name: Mapped[str | None] = mapped_column(sa.String(200))
    platform: Mapped[str | None] = mapped_column(sa.String(20))  # web | ios | api
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    last_used_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    expires_at: Mapped[dt.datetime] = mapped_column(TS)
    revoked_at: Mapped[dt.datetime | None] = mapped_column(TS)


class Transfer(Base):
    __tablename__ = "transfers"
    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    public_token: Mapped[str] = mapped_column(sa.String(64), unique=True, index=True)
    manage_token_hash: Mapped[str] = mapped_column(sa.String(64))
    idempotency_key: Mapped[str | None] = mapped_column(sa.String(100), unique=True)
    # uploading | active | expired | deleted | cancelled | abandoned
    status: Mapped[str] = mapped_column(sa.String(20), default="uploading", index=True)
    title: Mapped[str | None] = mapped_column(sa.String(300))
    sender_name: Mapped[str | None] = mapped_column(sa.String(200))
    sender_email: Mapped[str | None] = mapped_column(sa.String(320))
    recipient_email: Mapped[str | None] = mapped_column(sa.String(320))
    message: Mapped[str | None] = mapped_column(sa.Text)
    password_hash: Mapped[str | None] = mapped_column(sa.String(300))
    max_downloads: Mapped[int | None] = mapped_column(sa.Integer)
    download_count: Mapped[int] = mapped_column(sa.Integer, default=0)
    notify_on_download: Mapped[bool] = mapped_column(sa.Boolean, default=False)
    source: Mapped[str] = mapped_column(sa.String(20), default="api")  # web | ios | api
    expiry_seconds: Mapped[int] = mapped_column(sa.Integer)
    total_bytes: Mapped[int] = mapped_column(sa.BigInteger)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    last_activity_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow, index=True)
    completed_at: Mapped[dt.datetime | None] = mapped_column(TS)
    expires_at: Mapped[dt.datetime | None] = mapped_column(TS, index=True)
    hard_expires_at: Mapped[dt.datetime | None] = mapped_column(TS)
    ended_at: Mapped[dt.datetime | None] = mapped_column(TS)
    # Eliminación física: NULL mientras queden archivos en disco.
    physical_deleted_at: Mapped[dt.datetime | None] = mapped_column(TS)
    delete_attempts: Mapped[int] = mapped_column(sa.Integer, default=0)
    last_delete_error: Mapped[str | None] = mapped_column(sa.Text)
    expiry_notified_at: Mapped[dt.datetime | None] = mapped_column(TS)

    files: Mapped[list["TransferFile"]] = relationship(
        back_populates="transfer", cascade="all, delete-orphan", order_by="TransferFile.position"
    )


class TransferFile(Base):
    __tablename__ = "transfer_files"
    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    transfer_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("transfers.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(sa.Integer, default=0)
    name: Mapped[str] = mapped_column(sa.String(255))
    relative_path: Mapped[str] = mapped_column(sa.String(1024))
    mime: Mapped[str | None] = mapped_column(sa.String(200))
    size: Mapped[int] = mapped_column(sa.BigInteger)
    received_bytes: Mapped[int] = mapped_column(sa.BigInteger, default=0)
    sha256_expected: Mapped[str | None] = mapped_column(sa.String(64))
    sha256: Mapped[str | None] = mapped_column(sa.String(64))
    # DEK del archivo envuelta con la KEK (crypto.new_file_key). NULL = archivo heredado sin cifrar o clave destruida.
    enc_key: Mapped[str | None] = mapped_column(sa.String(120))
    status: Mapped[str] = mapped_column(sa.String(20), default="pending")  # pending | complete | missing

    transfer: Mapped[Transfer] = relationship(back_populates="files")


class StorageState(Base):
    __tablename__ = "storage_state"
    id: Mapped[int] = mapped_column(sa.Integer, primary_key=True)
    used_bytes: Mapped[int] = mapped_column(sa.BigInteger, default=0)
    reserved_bytes: Mapped[int] = mapped_column(sa.BigInteger, default=0)
    last_level: Mapped[str] = mapped_column(sa.String(20), default="ok")
    __table_args__ = (
        sa.CheckConstraint("used_bytes >= 0 AND reserved_bytes >= 0", name="ck_storage_nonneg"),
    )


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(sa.String(100), primary_key=True)
    value: Mapped[object] = mapped_column(JSONB)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(sa.BigInteger, primary_key=True, autoincrement=True)
    ts: Mapped[dt.datetime] = mapped_column(TS, default=utcnow, index=True)
    actor: Mapped[str | None] = mapped_column(sa.String(100))
    action: Mapped[str] = mapped_column(sa.String(100), index=True)
    target: Mapped[str | None] = mapped_column(sa.String(100))
    detail: Mapped[dict | None] = mapped_column(JSONB)


class DailyStat(Base):
    __tablename__ = "daily_stats"
    day: Mapped[dt.date] = mapped_column(sa.Date, primary_key=True)
    bytes_freed: Mapped[int] = mapped_column(sa.BigInteger, default=0)
    bytes_uploaded: Mapped[int] = mapped_column(sa.BigInteger, default=0)
    transfers_created: Mapped[int] = mapped_column(sa.Integer, default=0)
    transfers_expired: Mapped[int] = mapped_column(sa.Integer, default=0)
    downloads: Mapped[int] = mapped_column(sa.Integer, default=0)


class UserToken(Base):
    """Tokens de un solo uso: verificación de correo y recuperación de contraseña."""
    __tablename__ = "user_tokens"
    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(sa.String(30))  # verify_email | reset_password
    token_hash: Mapped[str] = mapped_column(sa.String(64), unique=True)
    expires_at: Mapped[dt.datetime] = mapped_column(TS)
    used_at: Mapped[dt.datetime | None] = mapped_column(TS)


class UserInvitation(Base):
    __tablename__ = "user_invitations"
    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(sa.String(64), unique=True)
    expires_at: Mapped[dt.datetime] = mapped_column(TS)
    quota_bytes: Mapped[int | None] = mapped_column(sa.BigInteger)  # cuota que recibirá la cuenta; None = sin cuota


class EmailOutbox(Base):
    __tablename__ = "email_outbox"
    id: Mapped[int] = mapped_column(sa.BigInteger, primary_key=True, autoincrement=True)
    to_addr: Mapped[str] = mapped_column(sa.String(320))
    subject: Mapped[str] = mapped_column(sa.String(300))
    body: Mapped[str] = mapped_column(sa.Text)
    status: Mapped[str] = mapped_column(sa.String(10), default="pending", index=True)  # pending|sent|failed
    attempts: Mapped[int] = mapped_column(sa.Integer, default=0)
    next_attempt_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    last_error: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    sent_at: Mapped[dt.datetime | None] = mapped_column(TS)


class Device(Base):
    """Token APNs de un dispositivo, ligado a la sesión que lo registró (se elimina al cerrar sesión)."""
    __tablename__ = "devices"
    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    token: Mapped[str] = mapped_column(sa.String(200), unique=True)
    environment: Mapped[str] = mapped_column(sa.String(12), default="production")  # sandbox | production
    platform: Mapped[str] = mapped_column(sa.String(10), default="ios")
    lang: Mapped[str] = mapped_column(sa.String(5), default="es")
    name: Mapped[str | None] = mapped_column(sa.String(200))
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    last_seen_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(sa.BigInteger, primary_key=True, autoincrement=True)
    ts: Mapped[dt.datetime] = mapped_column(TS, default=utcnow, index=True)
    type: Mapped[str] = mapped_column(sa.String(50), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid, index=True)  # destinatario (propietario)
    admin: Mapped[bool] = mapped_column(sa.Boolean, default=False)         # evento para administradores
    transfer_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    data: Mapped[dict | None] = mapped_column(JSONB)
    processed_at: Mapped[dt.datetime | None] = mapped_column(TS, index=True)


class Delivery(Base):
    __tablename__ = "deliveries"
    id: Mapped[int] = mapped_column(sa.BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[int] = mapped_column(sa.ForeignKey("events.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(sa.String(12))  # push | webhook | telegram
    target_id: Mapped[str | None] = mapped_column(sa.String(64))
    status: Mapped[str] = mapped_column(sa.String(10), default="pending", index=True)  # pending|sent|failed
    attempts: Mapped[int] = mapped_column(sa.Integer, default=0)
    next_attempt_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    last_error: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    sent_at: Mapped[dt.datetime | None] = mapped_column(TS)


class Webhook(Base):
    __tablename__ = "webhooks"
    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(sa.String(100))
    url: Mapped[str] = mapped_column(sa.String(1000))
    secret: Mapped[str] = mapped_column(sa.String(255))  # cifrado (crypto.seal)
    events: Mapped[list] = mapped_column(JSONB, default=list)  # ["*"] o tipos concretos
    active: Mapped[bool] = mapped_column(sa.Boolean, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


class ApiKey(Base):
    __tablename__ = "api_keys"
    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(sa.String(100))
    prefix: Mapped[str] = mapped_column(sa.String(12), unique=True, index=True)
    key_hash: Mapped[str] = mapped_column(sa.String(64))
    scopes: Mapped[list] = mapped_column(JSONB)
    rate_limit_per_minute: Mapped[int] = mapped_column(sa.Integer, default=120)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    last_used_at: Mapped[dt.datetime | None] = mapped_column(TS)
    revoked_at: Mapped[dt.datetime | None] = mapped_column(TS)


class AbuseReport(Base):
    __tablename__ = "abuse_reports"
    id: Mapped[int] = mapped_column(sa.BigInteger, primary_key=True, autoincrement=True)
    transfer_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, index=True)
    reason: Mapped[str] = mapped_column(sa.String(50))
    details: Mapped[str | None] = mapped_column(sa.Text)
    contact: Mapped[str | None] = mapped_column(sa.String(320))
    status: Mapped[str] = mapped_column(sa.String(12), default="open")  # open | actioned | dismissed
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
