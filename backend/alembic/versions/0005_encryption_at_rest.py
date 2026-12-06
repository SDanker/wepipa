"""Encrypt files at rest and sensitive columns (TOTP and webhook secrets)."""

from alembic import op
import sqlalchemy as sa

from app import crypto

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("transfer_files", sa.Column("enc_key", sa.String(120), nullable=True))
    op.alter_column("users", "totp_secret", type_=sa.String(255), existing_type=sa.String(64))
    op.alter_column("webhooks", "secret", type_=sa.String(255), existing_type=sa.String(100))
    conn = op.get_bind()
    for uid, value in conn.execute(sa.text(
            "SELECT id, totp_secret FROM users WHERE totp_secret IS NOT NULL AND totp_secret NOT LIKE 'enc:v1:%'")):
        conn.execute(sa.text("UPDATE users SET totp_secret = :v WHERE id = :id"),
                     {"v": crypto.seal(value, "totp"), "id": uid})
    for wid, value in conn.execute(sa.text("SELECT id, secret FROM webhooks WHERE secret NOT LIKE 'enc:v1:%'")):
        conn.execute(sa.text("UPDATE webhooks SET secret = :v WHERE id = :id"),
                     {"v": crypto.seal(value, "webhook"), "id": wid})


def downgrade() -> None:
    conn = op.get_bind()
    for uid, value in conn.execute(sa.text("SELECT id, totp_secret FROM users WHERE totp_secret LIKE 'enc:v1:%'")):
        conn.execute(sa.text("UPDATE users SET totp_secret = :v WHERE id = :id"),
                     {"v": crypto.unseal(value, "totp"), "id": uid})
    for wid, value in conn.execute(sa.text("SELECT id, secret FROM webhooks WHERE secret LIKE 'enc:v1:%'")):
        conn.execute(sa.text("UPDATE webhooks SET secret = :v WHERE id = :id"),
                     {"v": crypto.unseal(value, "webhook"), "id": wid})
    # Los archivos cifrados quedan ilegibles sin enc_key: la versión anterior no sabe descifrarlos.
    conn.execute(sa.text(
        "UPDATE transfers SET status = 'deleted', ended_at = now() WHERE status IN ('uploading', 'active') "
        "AND id IN (SELECT transfer_id FROM transfer_files WHERE enc_key IS NOT NULL)"))
    op.drop_column("transfer_files", "enc_key")
    op.alter_column("webhooks", "secret", type_=sa.String(100), existing_type=sa.String(255))
    op.alter_column("users", "totp_secret", type_=sa.String(64), existing_type=sa.String(255))
