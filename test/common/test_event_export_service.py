"""
Tests for seller event CSV exports.
"""

import csv
from datetime import datetime, timedelta
from io import StringIO
from types import SimpleNamespace
import pytz

from common.event_export_service import (
    export_customer_data_to_csv,
    export_event_summary_to_csv,
)


def parse_csv(csv_data):
    """Parse CSV text into rows for readable assertions."""
    return list(csv.reader(StringIO(csv_data)))


def test_combined_summary_preserves_seller_names_and_combines_totals():
    events = [
        SimpleNamespace(
            seller_name=name,
            title="Shared show title",
            total_tickets=tickets,
            total_revenue_usd=revenue,
            orders=[],
        )
        for name, tickets, revenue in [
            ('Seller, "One"', 2, 25),
            ("Seller Two", 3, 50),
        ]
    ]
    rows = parse_csv(
        export_event_summary_to_csv("user@example.com", events, False, True)
    )
    assert rows[3] == ["Shows Listed:", "2"]
    assert rows[5][0] == "Seller Name"
    assert [row[0] for row in rows[6:8]] == ['Seller, "One"', "Seller Two"]
    assert rows[-1] == ["Totals", "", "", "", "", "0", "5", "0", "0", "0.00", "75.00"]


def test_event_summary_export_formats_rows_and_escapes_csv_values():
    event = SimpleNamespace(
        seller_name="Example Seller",
        event_id=123,
        event_date="2025-03-04T00:00:00",
        title='A "Great" Show',
        venue=SimpleNamespace(
            name="The Hall",
            city="Los Angeles",
            state="CA",
            country=SimpleNamespace(country_id=235, country_name="United States"),
        ),
        total_tickets=2,
        total_revenue_usd=100.25,
        total_service_fees_usd=5.5,
        orders=[],
        ticket_types=[],
        has_ticket_type_data=False,
        ticket_partner_event_id=None,
    )

    rows = parse_csv(
        export_event_summary_to_csv("user@example.com", [event], True, True)
    )

    assert rows[0] == ["Summary for:", "Generated:"]
    assert rows[1][0] == "user@example.com"
    assert rows[3] == ["Shows Listed:", "1"]
    day = datetime.now(pytz.timezone("America/Los_Angeles")).date() - timedelta(days=1)
    assert rows[5][:5] + rows[5][5::2] == [
        "Seller Name",
        "EventId",
        "Date",
        "Venue",
        "Location",
        f"Tickets ({day:%m/%d/%Y})",
        f"Refunds ({day:%m/%d/%Y})",
        f"Revenue (USD - {day:%m/%d/%Y})",
        f"Service Fees (USD - {day:%m/%d/%Y})",
        f"Gross Revenue (USD - {day:%m/%d/%Y})",
    ]
    assert rows[6] == [
        "Example Seller",
        "123",
        "03/04/2025",
        "The Hall",
        "Los Angeles, CA",
        "0",
        "2",
        "0",
        "",
        "0.00",
        "100.25",
        "0.00",
        "5.50",
        "0.00",
        "105.75",
    ]
    assert rows[7] == [
        "Totals",
        "",
        "",
        "",
        "",
        "0",
        "2",
        "0",
        "0",
        "0.00",
        "100.25",
        "0.00",
        "5.50",
        "0.00",
        "105.75",
    ]
    assert rows[5][6::2] == [
        "Total Tickets",
        "Total Refunds",
        "Total Revenue (USD)",
        "Total Service Fees (USD)",
        "Total Gross Revenue (USD)",
    ]


def test_customer_data_export_formats_order_and_optional_currency_columns():
    ticket = SimpleNamespace(
        ticket_type="VIP",
        attendee_first_name="Ada",
        attendee_last_name="Lovelace",
        shirt_size="M",
        is_refunded=False,
    )
    order = SimpleNamespace(
        seller_name="Example Seller",
        purchaser_first_name="Ada",
        purchaser_last_name="Lovelace",
        purchaser_zip_code="90210",
        purchaser_ip_address="192.0.2.1",
        purchase_timestamp="2025-03-04T16:05:00",
        original_order_id=77,
        is_comped=False,
        is_deleted=False,
        has_refunds=False,
        has_chargebacks=False,
        is_active=True,
        event_date="2025-05-06T00:00:00",
        event_title="A Show",
        num_tickets=1,
        revenue=20,
        revenue_usd=21,
        service_fees=2,
        service_fees_usd=2.1,
        currency_abbrev="EUR",
        currency_symbol="€",
        exchange_rate=1.05,
        email="ada@example.com",
        phone="555-0100",
        venue="The Hall",
        event_address="1 Main St",
        event_city="Los Angeles",
        event_state="CA",
        event_zip="90001",
        event_country="United States",
        tickets=[ticket],
    )
    event = SimpleNamespace(
        has_phone_data=True,
        has_shirt_data=True,
        has_non_usa_orders=True,
        non_usa_currency_symbol="€",
        orders=[order],
    )

    rows = parse_csv(export_customer_data_to_csv([event], True, True))

    assert rows[0][12:16] == [
        "Original Price (€)",
        "Exchange Rate (€ to USD)",
        "Original Service Fees (€)",
        "Service Fees (USD)",
    ]
    assert rows[0][-9:] == [
        "Email",
        "Phone",
        "Shirt Sizes",
        "Venue",
        "Event Address",
        "Event City",
        "Event State",
        "Event Zip",
        "Event Country",
    ]
    assert rows[1][1:12] == [
        "Lovelace, Ada",
        "90210",
        "192.0.2.1",
        "Ada Lovelace",
        "03/04/2025 4:05 PM",
        "77",
        "Active",
        "05/06/2025",
        "A Show",
        "VIP (1)",
        "1",
    ]
    assert rows[1][12:17] == ["20.00 €", "1.05", "2.00 €", "2.10", "21.00"]
