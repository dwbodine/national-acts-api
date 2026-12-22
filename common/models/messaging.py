"""
Models for Twilio/SendGrid
"""

from dataclasses import dataclass


@dataclass
class EmailAttachment:
    """An email file with raw bytes or UTF-8 text content."""

    filename: str
    content: bytes | str
    content_type: str = "application/octet-stream"


class SendEmailResult:
    """
    Class for sending email
    """

    def __init__(self, success: bool, error: str = None):
        self.success = success
        self.error = error
