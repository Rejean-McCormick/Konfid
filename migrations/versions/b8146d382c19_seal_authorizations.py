"""Store idempotent seal authorizations."""

from alembic import op
import sqlalchemy as sa

revision = "b8146d382c19"
down_revision = "e61c8a7d2f04"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "seal_authorizations",
        sa.Column("operation_key", sa.String(71), primary_key=True),
        sa.Column("request_digest", sa.String(71), nullable=False),
        sa.Column("decision_id", sa.String(256), nullable=False),
        sa.Column("expires_at", sa.Integer(), nullable=False),
        sa.Column("proof", sa.Text(), nullable=False),
    )


def downgrade():
    op.drop_table("seal_authorizations")
