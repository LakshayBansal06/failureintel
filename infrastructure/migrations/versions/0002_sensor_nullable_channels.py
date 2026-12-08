"""sensor windows: load and temperature may be unrecorded (real public datasets)

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("sensor_windows") as b:
        b.alter_column("load_pct", existing_type=sa.Float(), nullable=True)
        b.alter_column("temperature_c", existing_type=sa.Float(), nullable=True)


def downgrade() -> None:
    with op.batch_alter_table("sensor_windows") as b:
        b.alter_column("load_pct", existing_type=sa.Float(), nullable=False)
        b.alter_column("temperature_c", existing_type=sa.Float(), nullable=False)
