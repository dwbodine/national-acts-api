"""Partner Admin grants support both fresh and seeded databases."""

from pathlib import Path
import shutil

import pytest
from test_migrations import database  # pylint: disable=unused-import

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("permission_ids", [[], [4], [4, 5, 6]])
def test_partner_admin_grants_existing_permissions(database, permission_ids):
    run, engine, root = database
    shutil.copytree(
        Path(__file__).resolve().parents[2] / "migrations/versions",
        root / "migrations/versions",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    run("upgrade", "0011_stripe_is_reconciled")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO Roles (RoleId, RoleName) VALUES (2, 'Existing role')"
        )
        for permission_id in permission_ids:
            connection.exec_driver_sql(
                "INSERT INTO Permissions (PermissionId, PermissionName) VALUES (?, ?)",
                (permission_id, f"Permission {permission_id}"),
            )
        if 6 in permission_ids:
            connection.exec_driver_sql(
                "INSERT INTO RolePermissions (RoleId, PermissionId) VALUES (2, 4), (2, 6)"
            )
    run("upgrade")
    run("check")
    with engine.connect() as connection:
        grants = (
            connection.exec_driver_sql(
                "SELECT rp.PermissionId FROM RolePermissions rp "
                "JOIN Roles r ON r.RoleId = rp.RoleId "
                "WHERE r.RoleName = 'Partner Admin' ORDER BY rp.PermissionId"
            )
            .scalars()
            .all()
        )
        assert grants == permission_ids
    run("downgrade", "0011_stripe_is_reconciled")
    run("upgrade")
