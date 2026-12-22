"""Configure nightly event reports for user 138."""

from alembic import op

revision = "0013_nightly_event_report"
down_revision = "0012_view_extended_fees_permission"
branch_labels = None
depends_on = None


def upgrade():
    """Add report preferences and update the requested user and seller roles."""
    op.execute("""ALTER TABLE Users
        ADD COLUMN SendNightlyEventReport TINYINT NOT NULL DEFAULT 0,
        ADD COLUMN NightlyEventReportEmail VARCHAR(50) NULL""")
    op.execute("""UPDATE Users
        SET SendNightlyEventReport=1, NightlyEventReportEmail='dwbodine@gmail.com'
        WHERE UserId=138""")
    op.execute("UPDATE UserSeller SET RoleId=7 WHERE UserId=138")


def downgrade():
    """Remove report preferences; prior seller roles are unknown and retained."""
    op.execute("UPDATE UserSeller SET RoleId=2 WHERE UserId=138")
    op.execute("""ALTER TABLE Users
        DROP COLUMN NightlyEventReportEmail,
        DROP COLUMN SendNightlyEventReport""")
