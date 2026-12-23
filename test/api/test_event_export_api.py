"""
Tests for authenticated seller event export routes.
"""

from types import SimpleNamespace

import pytest

from api import event_api


def test_user_summary_delegates_to_service(monkeypatch, client):
    monkeypatch.setenv("CRON_API_KEY", "test-key")
    captured = {}

    def export(username, **kwargs):
        captured.update(username=username, **kwargs)
        return "Seller Name,Title\nExample,Show\n"

    monkeypatch.setattr(event_api, "export_event_summary_to_csv_by_user", export)
    response = client.get(
        "/events/export/user-summary?email=dwbodine@hotmail.com&start=100&end=200",
        headers={"x-api-key": "test-key"},
    )
    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    assert captured == {"username": "dwbodine@hotmail.com", "start": 100, "end": 200}
    assert response.get_data(as_text=True) == "Seller Name,Title\nExample,Show\n"


@pytest.mark.parametrize("status", [403, 404])
def test_user_summary_maps_service_errors(monkeypatch, client, status):
    monkeypatch.setenv("CRON_API_KEY", "test-key")

    def export(*args, **kwargs):
        raise event_api.UserEventExportError("Cannot export", status)

    monkeypatch.setattr(event_api, "export_event_summary_to_csv_by_user", export)
    response = client.get(
        "/events/export/user-summary?email=user@example.com",
        headers={"x-api-key": "test-key"},
    )
    assert response.status_code == status
    assert response.get_json() == {"msg": "Cannot export"}


@pytest.mark.parametrize(
    "key,email,status", [("wrong", "user@example.com", 401), ("test-key", "", 400)]
)
def test_user_summary_validates_request(monkeypatch, client, key, email, status):
    monkeypatch.setenv("CRON_API_KEY", "test-key")
    response = client.get(
        f"/events/export/user-summary?email={email}", headers={"x-api-key": key}
    )
    assert response.status_code == status


def test_summary_export_requires_export_permission_and_limits_financial_columns(
    monkeypatch, client, auth_headers
):
    seller = SimpleNamespace(seller_id=9, permissions=[6])
    user = SimpleNamespace(
        username="user@example.com", is_admin=False, sellers=[seller]
    )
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
    assert '"Summary for:","Generated:"' in response.get_data(as_text=True)
    assert '"user@example.com"' in response.get_data(as_text=True)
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
