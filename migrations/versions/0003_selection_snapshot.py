"""Add historical candidate snapshots and durable HTTP idempotency."""
from alembic import op
revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.execute('ALTER TABLE selection_items ADD COLUMN candidate_snapshot jsonb')
    op.execute('''CREATE TABLE selection_keys (key text PRIMARY KEY, fingerprint text NOT NULL,
    selection_id uuid UNIQUE NOT NULL REFERENCES selections(id), created_at timestamptz NOT NULL DEFAULT now())''')


def downgrade():
    op.execute('DROP TABLE selection_keys')
    op.execute('ALTER TABLE selection_items DROP COLUMN candidate_snapshot')
