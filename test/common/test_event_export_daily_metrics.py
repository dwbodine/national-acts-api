"""Daily exports use Pacific calendar boundaries and dated refund activity."""

import csv
from datetime import datetime, timedelta
from io import StringIO
from types import SimpleNamespace

import pytest

from common import event_export_service as service


@pytest.mark.parametrize(
    "timestamp,zone",
    [
        ("2026-12-22T20:15:30+00:00", "PST"),
        ("2026-07-22T19:15:30+00:00", "PDT"),
    ],
)
def test_summary_title_uses_current_pacific_time(monkeypatch, timestamp, zone):
    instant = datetime.fromisoformat(timestamp)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz)

    monkeypatch.setattr(service, "datetime", Clock)
    rows = list(
        csv.reader(
            StringIO(
                service.export_event_summary_to_csv(
                    "user@example.com",
                    [SimpleNamespace()],
                    False,
                    False,
                    show_totals=False,
                )
            )
        )
    )
    expected_date = "12/22/2026" if zone == "PST" else "07/22/2026"
    assert rows[0] == ["Summary for:", "Generated:"]
    assert rows[1] == ["user@example.com", f"{expected_date} 12:15:30 PM {zone}"]


@pytest.mark.parametrize("today", ["2026-12-22", "2026-03-09", "2026-11-02"])
def test_daily_metrics_boundaries_refunds_and_group_totals(monkeypatch, today):
    now = service._PACIFIC_TZ.localize(datetime.fromisoformat(today))

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(service, "datetime", Clock)
    day = now.date() - timedelta(days=1)
    start = service._PACIFIC_TZ.localize(datetime.combine(day, datetime.min.time()))
    end = now

    def order(timestamp, **overrides):
        data = dict(
            purchase_unix_timestamp=timestamp,
            num_tickets=2,
            revenue_usd=100,
            service_fees_usd=10,
            tickets=[],
            exchange_rate=1.5,
            partner_processing_fee="1",
            stripe_processing_fee="2",
            insurance="3",
            radar_fee="4",
            net_service_fees="5",
        )
        data.update(overrides)
        return SimpleNamespace(**data)

    orders = [
        order(start.timestamp()),
        order(
            start.timestamp() - 1,
            tickets=[SimpleNamespace(is_refunded=True, refund_date=str(day), price=20)],
        ),
        order(end.timestamp()),
        order(end.timestamp() - 1, is_deleted=True),
        order(end.timestamp() - 1, is_comped=True),
    ]
    events = [
        SimpleNamespace(
            seller_id=seller_id,
            seller_name=name,
            orders=orders,
            total_tickets=12,
            num_tickets_refunded=2,
            total_revenue_usd=400,
            revenue_refunded_usd=30,
            total_service_fees_usd=40,
            seller_rate_percent=0.1,
        )
        for seller_id, name in [(2, "Beta"), (1, "Alpha")]
    ]
    rows = list(
        csv.reader(
            StringIO(
                service.export_event_summary_to_csv(
                    "user@example.com",
                    events,
                    True,
                    True,
                    show_order_fees=True,
                    group_by_seller=True,
                )
            )
        )
    )
    assert rows[1] == ["user@example.com", f"{now:%m/%d/%Y %I:%M:%S %p %Z}"]
    header = next(row for row in rows if row and row[0] == "Seller Name")
    expected = {
        "Tickets": "2",
        "Refunds": "1",
        "Revenue (USD)": "70.00",
        "Service Fees (USD)": "10.00",
        "TS PF (USD)": "1.00",
        "Gross Revenue (USD)": "80.00",
        "Processing Fees (USD)": "2.00",
        "Insurance (USD)": "3.00",
        "Radar Fees (USD)": "4.00",
        "Net Service Fees (USD)": "5.00",
    }
    for name in ["Alpha", "Alpha Totals", "Beta", "Beta Totals"]:
        row = next(row for row in rows if row and row[0] == name)
        for metric, value in expected.items():
            dated_metric = (
                metric.replace("(USD)", f"(USD - {day:%m/%d/%Y})")
                if "(USD)" in metric
                else f"{metric} ({day:%m/%d/%Y})"
            )
            assert row[header.index(dated_metric)] == value
        assert row[header.index("Total Revenue (USD)")] == "370.00"
        assert row[header.index("Total Gross Revenue (USD)")] == "410.00"
    for metric, value in expected.items():
        total = next(row for row in rows if row and row[0] == metric)
        expected_total = (
            str(int(value) * 2)
            if metric in {"Tickets", "Refunds"}
            else f"{float(value) * 2:.2f}"
        )
        assert total[1] == expected_total
    gross_summary = next(row for row in rows if row and row[0] == "Gross Revenue (USD)")
    assert gross_summary == ["Gross Revenue (USD)", "160.00", "820.00"]


def test_daily_empty_orders_and_hidden_revenue():
    events = [
        SimpleNamespace(
            seller_id=1,
            seller_name="Hidden",
            orders=[],
            total_tickets=0,
            num_tickets_refunded=0,
        )
    ]
    rows = list(
        csv.reader(
            StringIO(
                service.export_event_summary_to_csv(
                    "user@example.com",
                    events,
                    False,
                    False,
                    show_order_fees=True,
                    show_summary=False,
                )
            )
        )
    )
    assert len(rows[0]) == 9
    assert rows[1][5:] == ["0", "0", "0", "0"]
    assert rows[-1][5:] == ["0", "0", "0", "0"]


def test_daily_missing_fees_remain_blank_and_refunds_can_be_negative():
    day = datetime(2026, 12, 21).date()
    event = SimpleNamespace(
        orders=[
            SimpleNamespace(
                purchase_date=str(day),
                num_tickets=1,
                revenue_usd=10,
                tickets=[
                    SimpleNamespace(is_refunded=True, refund_date=str(day), price=20)
                ],
            )
        ]
    )
    metrics = service._previous_day_metrics(event, day)
    assert metrics["Revenue (USD)"] == "-10.00"
    assert metrics["Gross Revenue (USD)"] == "-10.00"
    assert metrics["Processing Fees (USD)"] == ""


@pytest.mark.parametrize(
    "show_revenue,show_fees",
    [
        (False, False),
        (True, False),
        (False, True),
        (True, True),
    ],
)
def test_gross_revenue_requires_both_financial_columns(show_revenue, show_fees):
    event = SimpleNamespace(
        orders=[],
        total_tickets=0,
        num_tickets_refunded=0,
        total_revenue_usd=100,
        revenue_refunded_usd=20,
        total_service_fees_usd=5,
    )
    rows = list(
        csv.reader(
            StringIO(
                service.export_event_summary_to_csv(
                    "user@example.com",
                    [event],
                    show_fees,
                    show_revenue,
                    group_by_seller=True,
                )
            )
        )
    )
    header = next(row for row in rows if row and row[0] == "Seller Name")
    gross_summary = [row for row in rows if row and row[0] == "Gross Revenue (USD)"]
    day = datetime.now(service._PACIFIC_TZ).date() - timedelta(days=1)
    gross_header = f"Gross Revenue (USD - {day:%m/%d/%Y})"
    if show_revenue and show_fees:
        assert gross_header in header
        assert "Total Gross Revenue (USD)" in header
        assert gross_summary == [["Gross Revenue (USD)", "0.00", "85.00"]]
    else:
        assert gross_header not in header
        assert "Total Gross Revenue (USD)" not in header
        assert gross_summary == []


def test_purchase_date_fallback_and_timezone_conversion():
    assert (
        str(
            service._purchase_day(
                SimpleNamespace(
                    purchase_unix_timestamp=0, purchase_timestamp="2026-12-22T07:59:59Z"
                )
            )
        )
        == "2026-12-21"
    )
    assert (
        str(service._purchase_day(SimpleNamespace(purchase_date="2026-12-21")))
        == "2026-12-21"
    )
    assert service._purchase_day(SimpleNamespace(purchase_date="invalid")) is None
    assert (
        str(
            service._purchase_day(
                SimpleNamespace(purchase_timestamp="2026-12-22T07:59:59Z")
            )
        )
        == "2026-12-21"
    )
    assert (
        str(
            service._purchase_day(
                SimpleNamespace(purchase_timestamp="2026-12-22T08:00:00Z")
            )
        )
        == "2026-12-22"
    )
