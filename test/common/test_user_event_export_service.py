"""User exports run without Flask and preserve access and query rules."""

from types import SimpleNamespace
import csv
from io import StringIO
from datetime import datetime
from unittest.mock import Mock

import pytest

from common import event_export_service as service


@pytest.fixture
def setup_export(monkeypatch):
    user = SimpleNamespace(is_active=True, is_admin=False, sellers=[
        SimpleNamespace(seller_id=9, permissions=[6, 3], hide_seller_rate=False),
        SimpleNamespace(seller_id=10, permissions=[6], hide_seller_rate=True),
        SimpleNamespace(seller_id=11, permissions=[], hide_seller_rate=False),
    ])
    lookup = Mock(return_value=user)
    query = Mock(return_value=[object()])
    formatter = Mock(return_value="csv output")
    monkeypatch.setattr(service.UserService, "get_user_by_user_name", lookup)
    monkeypatch.setattr(service.EventService, "get_events_and_orders", query)
    monkeypatch.setattr(service, "export_event_summary_to_csv", formatter)
    return user, lookup, query, formatter


def test_export_by_user_without_request(setup_export):
    _, lookup, query, formatter = setup_export
    before = int(datetime.now().timestamp())
    assert service.export_event_summary_to_csv_by_user("user@example.com") == "csv output"
    lookup.assert_called_once_with("user@example.com", fetch_sellers=True)
    args = query.call_args.kwargs
    assert before <= args.pop("start") <= int(datetime.now().timestamp())
    assert args == dict(get_orders=True, seller_ids=[9, 10], end=None,
                        exclude_external=True, is_portal=True)
    formatter.assert_called_once_with(query.return_value, show_service_fees=False,
                                     show_revenue_data=True, show_order_fees=False,
                                     show_seller_rate_ids={9}, group_by_seller=True)


def test_export_by_user_preserves_dates(setup_export):
    service.export_event_summary_to_csv_by_user("user@example.com", start=100, end=200)
    assert setup_export[2].call_args.kwargs["start"] == 100
    assert setup_export[2].call_args.kwargs["end"] == 200


def test_grouped_summary_has_top_totals_and_seller_subtotals():
    events = [
        SimpleNamespace(seller_id=seller_id, seller_name=name,
                        total_tickets=tickets, total_tickets_refunded=1,
                        total_revenue_usd=revenue, revenue_refunded_usd=5,
                        seller_rate_percent=0.1)
        for seller_id, name, tickets, revenue in [
            (10, "Beta", 3, 50), (9, "Alpha", 2, 30), (10, "Beta", 4, 60)
        ]
    ]
    rows = list(csv.reader(StringIO(service.export_event_summary_to_csv(
        events, False, True, show_seller_rate_ids={9}, group_by_seller=True
    ))))
    assert rows[:9] == [
        ["Summary"],
        [],
        [],
        ["Totals"],
        ["Shows Listed:", "3"],
        ["Tickets sold", "9"],
        ["Tickets refunded", "3"],
        ["Revenue (USD)", "125.00"],
        ["Net Revenue (USD)", ""],
    ]
    assert [row[0] for row in rows[11:] if row] == [
        "Alpha", "Alpha Totals", "Beta", "Beta", "Beta Totals"
    ]
    assert rows[12][4:] == ["2", "1", "25.00", "22.50"]
    assert rows[-2][4:] == ["7", "2", "100.00", ""]


@pytest.mark.parametrize("case,status", [
    ("missing", 404), ("inactive", 403), ("admin", 403),
    ("no sellers", 403), ("no permission", 403),
])
def test_export_rejects_ineligible_users(setup_export, case, status):
    user, lookup, query, _ = setup_export
    if case == "missing":
        lookup.return_value = None
    elif case == "inactive":
        user.is_active = False
    elif case == "admin":
        user.is_admin = True
    elif case == "no sellers":
        user.sellers = []
    else:
        for seller in user.sellers:
            seller.permissions = []
    with pytest.raises(service.UserEventExportError) as error:
        service.export_event_summary_to_csv_by_user("user@example.com")
    assert error.value.status_code == status
    query.assert_not_called()
