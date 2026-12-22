"""Date rules for memberships, kept free of Flask and SQL so they are easy to test."""
from datetime import date, timedelta

PERIOD_DAYS = {"Monthly": 30, "3-Month": 90, "Yearly": 365}


def first_end_date(start_date, days):
    return (date.fromisoformat(start_date) + timedelta(days=days)).isoformat()


def renewed_end_date(end_date, days, today=None):
    """Move the end date forward by `days`.

    An active membership continues from its current end date, so no paid day is
    lost. An expired one continues from today, so the gap is not charged.
    """
    today = today or date.today()
    base = max(date.fromisoformat(end_date), today)
    return (base + timedelta(days=days)).isoformat()


def membership_status(end_date, today=None):
    """Active up to and including the end date, Expired after it."""
    if not end_date:
        return "No membership"
    today = today or date.today()
    return "Active" if date.fromisoformat(end_date) >= today else "Expired"
