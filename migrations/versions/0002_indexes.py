"""Indexes for catalog joins, available offers and pending imports."""
from alembic import op
revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute('CREATE INDEX modifications_model_idx ON modifications(model_id)')  # join catalog to exact SKU
    op.execute('CREATE INDEX offers_available_idx ON offers(modification_id,price_rub) WHERE in_stock')
    op.execute("CREATE INDEX imports_pending_idx ON imports(created_at) WHERE status='uploaded'")


def downgrade():
    for name in ('imports_pending_idx','offers_available_idx','modifications_model_idx'):
        op.execute(f'DROP INDEX {name}')
