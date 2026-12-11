"""Add the View Extended Fees permission and Partner Admin role."""

from alembic import op

revision = "0012_view_extended_fees_permission"
down_revision = "0011_stripe_is_reconciled"
branch_labels = None
depends_on = None


def upgrade():
    """Insert the View Extended Fees permission."""
    op.execute("""INSERT INTO Permissions (PermissionId, PermissionName)
        VALUES (16, 'View Extended Fees')""")
    op.execute("""INSERT INTO Roles (RoleName)
        VALUES ('Partner Admin')""")
    op.execute("""INSERT INTO RolePermissions (RoleId, PermissionId)
        SELECT partner.RoleId, permissions.PermissionId
        FROM Roles AS partner
        CROSS JOIN (
            SELECT PermissionId FROM RolePermissions WHERE RoleId = 2
            UNION SELECT 4
            UNION SELECT 5
        ) AS permissions
        WHERE partner.RoleName = 'Partner Admin'""")


def downgrade():
    """Remove the Partner Admin role and View Extended Fees permission."""
    op.execute("""DELETE FROM RolePermissions
        WHERE RoleId IN (
            SELECT RoleId FROM Roles WHERE RoleName = 'Partner Admin'
        )""")
    op.execute("""DELETE FROM Roles
        WHERE RoleName = 'Partner Admin'""")
    op.execute("""DELETE FROM Permissions
        WHERE PermissionId = 16 AND PermissionName = 'View Extended Fees'""")
