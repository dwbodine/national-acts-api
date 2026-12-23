"""Nightly report preferences and role updates target only the requested user."""

from pathlib import Path
import shutil

import pytest
from test_migrations import database  # pylint: disable=unused-import

pytestmark = pytest.mark.integration


def test_nightly_event_report_migration(database):
    run, engine, root = database
    shutil.copytree(
        Path(__file__).resolve().parents[2] / "migrations/versions",
        root / "migrations/versions",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    run("upgrade", "0012_view_extended_fees")
    with engine.begin() as connection:
        for statement in [
            "INSERT INTO Roles (RoleId, RoleName) VALUES (2, 'Original'), (7, 'Target')",
            "INSERT INTO Sellers (SellerId, Name) VALUES (1, 'First'), (2, 'Second')",
            "INSERT INTO Users (UserId, Username, FirstName, LastName, Password) VALUES "
            "(138, 'target@example.com', 'Target', 'User', 'unused'), "
            "(139, 'other@example.com', 'Other', 'User', 'unused')",
            "INSERT INTO UserSeller (UserId, SellerId, RoleId) VALUES "
            "(138, 1, 2), (138, 2, 2), (139, 1, 2)",
        ]:
            connection.exec_driver_sql(statement)
    run("upgrade")
    run("check")
    run("upgrade")
    with engine.connect() as connection:
        assert [
            tuple(row)
            for row in connection.exec_driver_sql(
                "SELECT UserId, SendNightlyEventReport, NightlyEventReportEmail "
                "FROM Users ORDER BY UserId"
            )
        ] == [(138, 1, "dwbodine@gmail.com"), (139, 0, None)]
        assert [
            tuple(row)
            for row in connection.exec_driver_sql(
                "SELECT UserId, SellerId, RoleId FROM UserSeller ORDER BY UserId, SellerId"
            )
        ] == [(138, 1, 7), (138, 2, 7), (139, 1, 2)]
    run("downgrade", "0012_view_extended_fees")
    with engine.connect() as connection:
        columns = {
            row[0] for row in connection.exec_driver_sql("SHOW COLUMNS FROM Users")
        }
        assert "SendNightlyEventReport" not in columns
        assert "NightlyEventReportEmail" not in columns
