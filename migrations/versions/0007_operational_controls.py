"""Transactional admin events and shared one-minute request quotas."""
from alembic import op

revision = "0007_operational_controls"
down_revision = "0006_price_refresh"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE audit_events (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        actor_id uuid NOT NULL,
        action text NOT NULL CHECK(action IN ('import_created','model_excluded')),
        target_id uuid NOT NULL, request_id varchar(128) NOT NULL
    )""")
    op.execute("CREATE INDEX audit_events_request_idx ON audit_events(request_id)")
    op.execute("""CREATE TABLE request_quotas (
        operation text NOT NULL, subject uuid NOT NULL, started_at timestamptz NOT NULL,
        hits integer NOT NULL CHECK(hits > 0), PRIMARY KEY (operation,subject)
    )""")


def downgrade():
    op.execute("DROP TABLE request_quotas")
    op.execute("DROP TABLE audit_events")
