"""
Constants file
"""

from enum import StrEnum, IntEnum

PAGE_SELLER_TYPE_IDS: list[int] = [7, 14, 15, 16, 17, 18, 19]
ARTIST_SELLER_TYPE: int = 7
US_STATES: list[str] = [
    "AL",
    "AK",
    "AZ",
    "AR",
    "CA",
    "CO",
    "CT",
    "DE",
    "DC",
    "FL",
    "GA",
    "HI",
    "ID",
    "IL",
    "IN",
    "IA",
    "KS",
    "KY",
    "LA",
    "ME",
    "MD",
    "MA",
    "MI",
    "MN",
    "MS",
    "MO",
    "MT",
    "NE",
    "NV",
    "NH",
    "NJ",
    "NM",
    "NY",
    "NC",
    "ND",
    "OH",
    "OK",
    "OR",
    "PA",
    "RI",
    "SC",
    "SD",
    "TN",
    "TX",
    "UT",
    "VT",
    "VA",
    "WA",
    "WV",
    "WI",
    "WY",
]


class ImageType(StrEnum):
    """
    Enum to translate to S3 bucket
    """

    HEADERS = "headers"
    HOMEBANNERS = "homebanners"
    LOGOS = "logos"
    PREVIEWS = "previews"
    THUMBNAILS = "thumbnails"
    EVENT_THUMBNAILS = "event_thumbnails"
    FEATURED_ARTISTS = "featured-artist"
    FAN_MOMENTS = "fan-moments"


class ArtistTitlePosition(IntEnum):
    """
    Enum to translate to artist title position
    """

    TOP = 0
    BOTTOM = 1


class TicketPartner(IntEnum):
    """
    Enum to translate to a ticket partner
    """

    NATIONAL_ACTS = 1
    TICKET_SOCKET = 2


class TicketCheckInStatus(IntEnum):
    """
    Enum to translate to a ticket check-in status
    """

    SUCCESS = 1
    ALREADY_CHECKED_IN = 2
    INVALID_TICKET = 3
    ERROR = 4


HEADER_IMAGE_WIDTH: int = 1600
HOMEBANNER_IMAGE_WIDTH: int = 1600
LOGO_IMAGE_WIDTH: int = 400
PREVIEW_IMAGE_WIDTH: int = 400
THUMBNAIL_IMAGE_WIDTH: int = 400
EVENT_THUMBNAIL_IMAGE_WIDTH: int = 100
FEATURED_ARTIST_IMAGE_WIDTH: int = 260
FAN_MOMENT_IMAGE_WIDTH: int = 1200
DEFAULT_COUNTRY_ID: int = 235

EXPORT_DATA_PERMISSION_ID: int = 6
VIEW_REVENUE_DATA_PERMISSION_ID: int = 3
VIEW_SERVICE_FEES_PERMISSION_ID: int = 4
VIEW_EXTENDED_FEES_PERMISSION_ID: int = 16
EXPORT_CUSTOMER_DATA_PERMISSION_ID: int = 11
