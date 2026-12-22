"""Template filters shared by every module."""
from datetime import date

from .memberships.rules import membership_status


def format_date(value):
    """2026-12-22 -> 22 Dec 2026"""
    if not value:
        return "Not given"
    parsed = date.fromisoformat(value)
    return f"{parsed.day} {parsed:%b %Y}"


def format_price(value):
    return f"{value:,.2f} TL"


def init_app(app):
    app.add_template_filter(format_date, "date")
    app.add_template_filter(format_price, "price")
    app.add_template_filter(membership_status, "membership_status")
