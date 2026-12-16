"""
Tests for authenticated seller event export routes.
"""

from types import SimpleNamespace

from api import event_api


def test_summary_export_requires_export_permission_and_limits_financial_columns(
    monkeypatch, client, auth_headers
):
    seller = SimpleNamespace(seller_id=9, permissions=[6])
    user = SimpleNamespace(is_admin=False, sellers=[seller])
    event = SimpleNamespace(
        seller_name="Example Seller",
        event_date="2025-03-04T00:00:00",
        title="A Show",
        venue=None,
        total_tickets=1,
        total_revenue=12,
        total_service_fees=2,
        orders=[],
        ticket_types=[],
        has_ticket_type_data=False,
        ticket_partner_event_id=None,
    )
    captured = {}

    class FakeEventService:
        def get_events_and_orders(self, **kwargs):
            captured["query"] = kwargs
            return [event]

    monkeypatch.setattr(event_api, "get_user_from_jwt", lambda: user)
    monkeypatch.setattr(event_api, "EventService", FakeEventService)

    response = client.get(
        "/events/export/summary?sellerId=9&showRevenueData=1&showServiceFees=1",
        headers=auth_headers(),
    )

    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    assert "attachment" in response.headers["Content-Disposition"]
    assert "Revenue (USD)" not in response.get_data(as_text=True)
    assert "Service Fees (USD)" not in response.get_data(as_text=True)
    assert captured["query"] == {
        "get_orders": True,
        "seller_id": 9,
        "exclude_external": True,
        "ignore_flags": True,
        "show_cancelled": True,
    }


def test_customer_export_requires_customer_export_permission(
    monkeypatch, client, auth_headers
):
    user = SimpleNamespace(
        is_admin=False,
        sellers=[SimpleNamespace(seller_id=9, permissions=[6])],
    )
    monkeypatch.setattr(event_api, "get_user_from_jwt", lambda: user)

    response = client.get(
        "/events/export/customer-data?sellerId=9",
        headers=auth_headers(),
    )

    assert response.status_code == 403
    assert response.get_json() == {"msg": "Unauthorized"}


def test_customer_export_returns_csv_for_authorized_seller(
    monkeypatch, client, auth_headers
):
    user = SimpleNamespace(
        is_admin=False,
        sellers=[SimpleNamespace(seller_id=9, permissions=[11])],
    )
    event = SimpleNamespace(
        has_phone_data=False,
        has_shirt_data=False,
        has_non_usa_orders=False,
        orders=[],
    )

    class FakeEventService:
        def get_events_and_orders(self, **kwargs):
            return [event]

    monkeypatch.setattr(event_api, "get_user_from_jwt", lambda: user)
    monkeypatch.setattr(event_api, "EventService", FakeEventService)

    response = client.get(
        "/events/export/customer-data?sellerId=9",
        headers=auth_headers(),
    )

    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    assert response.headers["Content-Disposition"] == (
        'attachment; filename="customer-data.csv"'
    )
    assert "Revenue (USD)" not in response.get_data(as_text=True)
    assert "Service Fees (USD)" not in response.get_data(as_text=True)


def test_summary_export_rejects_invalid_seller_id(client, auth_headers):
    response = client.get(
        "/events/export/summary?sellerId=0",
        headers=auth_headers(),
    )

    assert response.status_code == 400
    assert response.get_json() == {"msg": "Bad Request"}
