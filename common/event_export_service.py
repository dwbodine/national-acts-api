"""
CSV exports for seller event reports.
"""

import csv
from collections import Counter
from datetime import date, datetime, timezone
from io import StringIO
import math

import pytz

from common.constants import (
    DEFAULT_COUNTRY_ID,
    EXPORT_DATA_PERMISSION_ID,
    VIEW_REVENUE_DATA_PERMISSION_ID,
)
from common.event_service import EventService
from common.user_service import UserService

_PACIFIC_TZ = pytz.timezone("America/Los_Angeles")
_ORDER_FEE_FIELDS = (
    "partner_processing_fee",
    "stripe_processing_fee",
    "insurance",
    "radar_fee",
    "net_service_fees",
)


class UserEventExportError(ValueError):
    """A user cannot be exported; callers may map the status to an HTTP response."""

    def __init__(self, message, status_code):
        super().__init__(message)
        self.status_code = status_code


def _has_seller_permission(user, seller_id, permission_id):
    return user.is_admin or any(
        seller.seller_id == seller_id and permission_id in (seller.permissions or [])
        for seller in user.sellers or []
    )


def export_event_summary_to_csv_by_user(userName: str, *, start=None, end=None):
    """Build a user's CSV without a Flask request; optional dates are Unix seconds."""
    user = UserService().get_user_by_user_name(userName, fetch_sellers=True)
    if user is None:
        raise UserEventExportError("User not found", 404)

    if not user.is_active:
        raise UserEventExportError("User is inactive", 403)

    if user.is_admin:
        raise UserEventExportError("Cannot export events for admin users", 403)

    if not user.sellers or len(user.sellers) == 0:
        raise UserEventExportError("User has no sellers", 403)

    allowed_ids = {
        seller.seller_id
        for seller in user.sellers or []
        if _has_seller_permission(
            user, seller.seller_id, EXPORT_DATA_PERMISSION_ID
        )
    }
    seller_ids = sorted(allowed_ids)
    # An empty list removes the seller filter in EventService.
    if not seller_ids:
        raise UserEventExportError("No sellers available for export", 403)

    pacific_tz = pytz.timezone("America/Los_Angeles")
    today = datetime.now(pacific_tz)
    if start is None:
        start = int(today.timestamp())

    events = EventService().get_events_and_orders(
        get_orders=True,
        seller_ids=seller_ids,
        start=start,
        end=end,
        exclude_external=True,
        is_portal=True,
    )

    def show_column(permission_id):
        return any(
            _has_seller_permission(user, seller_id, permission_id)
            for seller_id in seller_ids
        )

    show_seller_rate_ids = {
        seller.seller_id
        for seller in user.sellers or []
        if seller.seller_id in seller_ids and not seller.hide_seller_rate
    }

    return export_event_summary_to_csv(
        events,
        show_service_fees=user.is_admin,
        show_revenue_data=show_column(VIEW_REVENUE_DATA_PERMISSION_ID),
        show_order_fees=user.is_admin,
        show_seller_rate_ids=show_seller_rate_ids,
        group_by_seller=True,
    )


def _csv_writer():
    output = StringIO()
    return output, csv.writer(output, quoting=csv.QUOTE_ALL, lineterminator="\n")


def _format_date(value, include_time=False):
    if value is None or value == "":
        return ""
    try:
        if isinstance(value, datetime):
            parsed = value
        elif isinstance(value, date):
            parsed = datetime.combine(value, datetime.min.time())
        elif isinstance(value, (int, float)):
            parsed = datetime.fromtimestamp(value / 1000, tz=timezone.utc)
        else:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (OverflowError, TypeError, ValueError):
        return str(value)

    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(_PACIFIC_TZ)
    if not include_time:
        return parsed.strftime("%m/%d/%Y")
    hour = parsed.strftime("%I").lstrip("0") or "0"
    return f"{parsed:%m/%d/%Y} {hour}:{parsed:%M} {parsed:%p}"


def _number(value, default=0.0):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if math.isfinite(result) else default


def _order_fee_totals(orders):
    totals = []
    for field in _ORDER_FEE_FIELDS:
        values = [getattr(order, field, None) for order in orders or []]
        if not values or any(value is None for value in values):
            totals.append("")
            continue
        try:
            amounts = [float(value) for value in values]
        except (TypeError, ValueError):
            totals.append("")
            continue
        if not all(math.isfinite(value) for value in amounts):
            totals.append("")
            continue
        totals.append(f"{sum(amounts):.2f}")
    return totals


def _ticket_type_totals(events):
    totals = Counter()
    known_types = set()
    for event in events:
        ticket_types = getattr(event, "ticket_types", []) or []
        has_ticket_types = getattr(event, "has_ticket_type_data", False)
        if has_ticket_types:
            known_types.update(
                ticket_type.ticket_type_name for ticket_type in ticket_types
            )
        type_names_by_id = {
            ticket_type.ticket_type_id: ticket_type.ticket_type_name
            for ticket_type in ticket_types
        }
        for order in getattr(event, "orders", []) or []:
            if not getattr(order, "is_active", False) or getattr(
                order, "is_deleted", False
            ):
                continue
            for ticket in getattr(order, "tickets", []) or []:
                if not getattr(ticket, "is_active", False):
                    continue
                type_name = type_names_by_id.get(
                    getattr(ticket, "ticket_type_id", None)
                )
                if (
                    type_name is None
                    and getattr(event, "ticket_partner_event_id", None)
                    and not has_ticket_types
                ):
                    type_name = getattr(ticket, "ticket_type", None)
                if type_name:
                    known_types.add(type_name)
                    totals[type_name] += 1
    return totals, known_types


def export_event_summary_to_csv(
    events,
    show_service_fees,
    show_revenue_data,
    show_order_fees=False,
    show_summary=True,
    show_totals=True,
    show_seller_rate_ids=None,
    group_by_seller=False,
):
    """Export event summary data to CSV format."""

    if not events:
        return ""

    show_seller_rate_column = (
        show_seller_rate_ids is not None and len(show_seller_rate_ids) > 0
    )

    output, writer = _csv_writer()
    if show_summary:
        writer.writerow(["Summary"])
        if group_by_seller:
            writer.writerow([])
        else:
            writer.writerow(["Shows Listed:", len(events)])

        ticket_totals, ticket_types = _ticket_type_totals(events)
        if ticket_types:
            writer.writerow(["Ticket Type breakdown:"])
            for ticket_type in sorted(ticket_types):
                writer.writerow([ticket_type, ticket_totals[ticket_type]])

    header = [
        "Seller Name",
        "Date",
        "Venue",
        "Location",
        "Tickets sold",
        "Tickets refunded",
    ]
    if show_revenue_data:
        header.append("Revenue (USD)")
    if show_service_fees:
        header.append("Service Fees (USD)")
    if show_order_fees and show_service_fees:
        header.extend(
            [
                "TS PF (USD)",
                "Processing Fees (USD)",
                "Insurance (USD)",
                "Radar Fees (USD)",
                "Net Service Fees (USD)",
            ]
        )
    if show_seller_rate_column:
        header.append("Net Revenue (USD)")
    if not group_by_seller:
        writer.writerow(header)

    seller_rows = {}

    total_tickets = 0
    total_tickets_refunded = 0
    total_revenue = 0.0
    total_net_revenue = 0.0
    for event in events:
        venue = getattr(event, "venue", None)
        venue_name = getattr(venue, "name", "") if venue else ""
        location = ""
        if venue:
            location = str(getattr(venue, "city", "") or "")
            state = getattr(venue, "state", None)
            if state and state.strip():
                location += f", {state}"
            country = getattr(venue, "country", None)
            if (
                country
                and getattr(country, "country_name", None)
                and getattr(country, "country_id", None) != DEFAULT_COUNTRY_ID
            ):
                location += f", {country.country_name}"

        tickets_sold = getattr(event, "total_tickets", None)
        tickets_refunded = getattr(event, "total_tickets_refunded", None)
        total_tickets += tickets_sold or 0
        total_tickets_refunded += tickets_refunded or 0
        revenue = getattr(event, "total_revenue_usd", 0) or 0
        revenue_refunded = getattr(event, "revenue_refunded_usd", 0) or 0
        revenue -= revenue_refunded
        event_fees = revenue * getattr(event, "seller_rate_percent", 0)
        net_revenue = revenue - event_fees

        total_net_revenue += net_revenue
        total_revenue += revenue
        row = [
            getattr(event, "seller_name", ""),
            _format_date(getattr(event, "event_date", None)),
            venue_name,
            location,
            tickets_sold,
            tickets_refunded,
        ]
        if show_revenue_data:
            row.append(f"{_number(revenue):.2f}")
        if show_service_fees:
            row.append(f"{_number(getattr(event, 'total_service_fees_usd', 0)):.2f}")
        if show_order_fees and show_service_fees:
            row.extend(_order_fee_totals(getattr(event, "orders", None)))
        if show_seller_rate_column:
            if event.seller_id in show_seller_rate_ids:
                row.append(f"{_number(net_revenue):.2f}")
            else:
                row.append("")
        if group_by_seller:
            seller_key = getattr(event, "seller_id", row[0])
            seller_rows.setdefault(seller_key, []).append(row)
        else:
            writer.writerow(row)

    if group_by_seller:
        def totals_row(label, rows):
            totals = [label, "", "", ""]
            for index in range(4, len(header)):
                values = [row[index] for row in rows]
                # Hidden or unavailable monetary values remain unavailable.
                if index >= 6 and any(value == "" for value in values):
                    totals.append("")
                elif index < 6:
                    totals.append(sum(value or 0 for value in values))
                else:
                    totals.append(f"{sum(_number(value) for value in values):.2f}")
            return totals

        groups = sorted(seller_rows.values(), key=lambda rows: str(rows[0][0]).casefold())
        if show_totals:
            overall_totals = totals_row(
                "Totals", [row for rows in groups for row in rows]
            )
            writer.writerow([])
            writer.writerow(["Totals"])
            writer.writerow(["Shows Listed:", len(events)])
            for label, value in zip(header[4:], overall_totals[4:]):
                writer.writerow([label, value])
        writer.writerow([])
        writer.writerow(header)
        for rows in groups:
            writer.writerows(rows)
            if show_totals:
                writer.writerow(totals_row(f"{rows[0][0]} Totals", rows))
            writer.writerow([])
        return output.getvalue()

    if show_totals:
        total_row = ["Totals", "", "", "", total_tickets, total_tickets_refunded]
        if show_revenue_data:
            total_row.append(f"{total_revenue:.2f}")
        if show_service_fees:
            total_row.append("0.00")
        if show_order_fees and show_service_fees:
            orders = (
                [
                    order
                    for event in events
                    for order in (getattr(event, "orders", None) or [])
                ]
                if all(getattr(event, "orders", None) for event in events)
                else []
            )
            total_row.extend(_order_fee_totals(orders))
        if show_seller_rate_column:
            total_row.append(f"{total_net_revenue:.2f}")
        writer.writerow(total_row)
    return output.getvalue()


# pylint: disable=too-many-return-statements


def _order_status(order):
    if getattr(order, "is_comped", False):
        return "Comped"
    if getattr(order, "is_deleted", False):
        return "Deleted"
    if getattr(order, "has_refunds", False):
        if any(
            not getattr(ticket, "is_refunded", False)
            for ticket in getattr(order, "tickets", []) or []
        ):
            return "Partially Refunded"
        return "Refunded"
    if getattr(order, "has_chargebacks", False):
        return "Charged Back"
    if not getattr(order, "is_active", False):
        return "Inactive"
    return "Active"


def _order_row(
    order,
    show_service_fees,
    show_revenue_data,
    has_phone_data,
    has_shirt_data,
    has_non_usa_orders,
    show_order_fees,
):
    num_tickets = getattr(order, "num_tickets", 0) or 0
    tickets = (getattr(order, "tickets", []) or []) if num_tickets > 0 else []
    ticket_type_counts = Counter(
        getattr(ticket, "ticket_type", "") for ticket in tickets
    )
    ticket_type_text = " / ".join(
        f"{ticket_type} ({count})" for ticket_type, count in ticket_type_counts.items()
    )
    attendee_names = ""
    shirts = ""
    for ticket in tickets:
        if attendee_names:
            attendee_names += " / "
        if shirts:
            shirts += " / "
        first_name = getattr(ticket, "attendee_first_name", None)
        last_name = getattr(ticket, "attendee_last_name", None)
        if first_name or last_name:
            attendee_names += f"{first_name or ''} {last_name or ''}"
        shirt_size = getattr(ticket, "shirt_size", None)
        if shirt_size:
            shirts += shirt_size
    purchaser_name = ""
    purchaser_first_name = getattr(order, "purchaser_first_name", None)
    purchaser_last_name = getattr(order, "purchaser_last_name", None)
    if purchaser_last_name or purchaser_first_name:
        purchaser_name = f"{purchaser_last_name or ''}, {purchaser_first_name or ''}"

    row = [
        getattr(order, "seller_name", ""),
        purchaser_name,
        getattr(order, "purchaser_zip_code", "") or "",
        getattr(order, "purchaser_ip_address", "") or "",
        attendee_names,
        _format_date(getattr(order, "purchase_timestamp", None), include_time=True),
        getattr(order, "original_order_id", ""),
        _order_status(order),
        _format_date(getattr(order, "event_date", None)),
        getattr(order, "event_title", ""),
        ticket_type_text,
        num_tickets,
    ]

    currency_symbol = getattr(order, "currency_symbol", "") or ""
    currency_abbrev = getattr(order, "currency_abbrev", None)
    if has_non_usa_orders:
        if show_revenue_data:
            original_price = f"{_number(getattr(order, 'revenue', 0)):.2f}"
            if currency_abbrev != "USD" and currency_symbol != "$":
                original_price += f" {currency_symbol}"
            row.extend(
                [
                    original_price,
                    getattr(order, "exchange_rate", ""),
                ]
            )
        if show_service_fees:
            original_fees = f"{_number(getattr(order, 'service_fees', 0)):.2f}"
            if currency_abbrev != "USD" and currency_symbol != "$":
                original_fees += f" {currency_symbol}"
            row.append(original_fees)
    if show_service_fees:
        row.append(f"{_number(getattr(order, 'service_fees_usd', 0)):.2f}")
    if show_revenue_data:
        row.append(f"{_number(getattr(order, 'revenue_usd', 0)):.2f}")
    if show_order_fees and show_service_fees:
        row.extend(_order_fee_totals([order]))
    row.append(getattr(order, "email", "") or "")
    if has_phone_data:
        row.append(getattr(order, "phone", "") or "")
    if has_shirt_data:
        row.append(shirts)
    row.extend(
        [
            getattr(order, "venue", "") or "",
            getattr(order, "event_address", "") or "",
            getattr(order, "event_city", "") or "",
            getattr(order, "event_state", "") or "",
            getattr(order, "event_zip", "") or "",
            getattr(order, "event_country", "") or "",
        ]
    )
    return row


def export_customer_data_to_csv(
    events, show_service_fees, show_revenue_data, show_order_fees=False
):
    """Export customer data to CSV format."""
    if not events:
        return ""

    has_phone_data = any(getattr(event, "has_phone_data", False) for event in events)
    has_shirt_data = any(getattr(event, "has_shirt_data", False) for event in events)
    has_non_usa_orders = any(
        getattr(event, "has_non_usa_orders", False) for event in events
    )
    currency_symbol = next(
        (
            getattr(event, "non_usa_currency_symbol", None)
            for event in events
            if getattr(event, "has_non_usa_orders", False)
        ),
        None,
    )

    header = [
        "Seller Name",
        "Purchaser Name",
        "Purchaser Zip",
        "Purchaser IP Address",
        "Attendee Name(s)",
        "Purchase Date",
        "Order Id",
        "Order Status",
        "Event Date",
        "Event Name",
        "Ticket Type",
        "Number of tickets",
    ]
    if has_non_usa_orders:
        if show_revenue_data:
            header.extend(
                [
                    f"Original Price ({currency_symbol})",
                    f"Exchange Rate ({currency_symbol} to USD)",
                ]
            )
        if show_service_fees:
            header.append(f"Original Service Fees ({currency_symbol})")
    if show_service_fees:
        header.append("Service Fees (USD)")
    if show_revenue_data:
        header.append("Revenue (USD)")
    if show_order_fees and show_service_fees:
        header.extend(
            [
                "TS PF (USD)",
                "Processing Fees (USD)",
                "Insurance (USD)",
                "Radar Fees (USD)",
                "Net Service Fees (USD)",
            ]
        )
    header.append("Email")
    if has_phone_data:
        header.append("Phone")
    if has_shirt_data:
        header.append("Shirt Sizes")
    header.extend(
        [
            "Venue",
            "Event Address",
            "Event City",
            "Event State",
            "Event Zip",
            "Event Country",
        ]
    )

    output, writer = _csv_writer()
    writer.writerow(header)
    for event in events:
        for order in getattr(event, "orders", []) or []:
            writer.writerow(
                _order_row(
                    order,
                    show_service_fees,
                    show_revenue_data,
                    has_phone_data,
                    has_shirt_data,
                    has_non_usa_orders,
                    show_order_fees,
                )
            )
    return output.getvalue()
