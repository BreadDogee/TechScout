from alembic import op

revision = "0006_price_refresh"
down_revision = "0005_photo_video_result_limit"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE offers ADD COLUMN price_listing_ids text[] NOT NULL DEFAULT '{}'")
    op.execute("ALTER TABLE offers ADD COLUMN price_attempted_on date")


def downgrade():
    op.execute("ALTER TABLE offers DROP COLUMN price_attempted_on, DROP COLUMN price_listing_ids")
