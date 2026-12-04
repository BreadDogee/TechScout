from alembic import op

revision = "0005_photo_video_result_limit"
down_revision = "0004_selection_rank"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE selection_items DROP CONSTRAINT selection_items_rank_check")
    op.execute("ALTER TABLE selection_items ADD CONSTRAINT selection_items_rank_check CHECK (rank BETWEEN 1 AND 9)")


def downgrade():
    op.execute("ALTER TABLE selection_items DROP CONSTRAINT selection_items_rank_check")
    op.execute("ALTER TABLE selection_items ADD CONSTRAINT selection_items_rank_check CHECK (rank BETWEEN 1 AND 5)")
