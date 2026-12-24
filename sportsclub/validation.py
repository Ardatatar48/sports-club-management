"""Server-side input checks shared by the forms.

Each function returns the cleaned value and, when the input is wrong, stores a
message in `errors` under the field's name.
"""
import re
from datetime import date, time

EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
PHONE = re.compile(r"\+?[0-9(][0-9 ()-]*")
MAX_TEXT = 100
MIN_PASSWORD_LENGTH = 8


def text(form, field, label, errors):
    value = " ".join(form.get(field, "").split())
    if not value:
        errors[field] = f"{label} is required."
    elif len(value) > MAX_TEXT:
        errors[field] = f"{label} can have at most {MAX_TEXT} characters."
    return value


def email(form, errors):
    value = text(form, "email", "Email", errors)
    if "email" not in errors and not EMAIL.fullmatch(value):
        errors["email"] = "Enter an email address like name@example.com."
    return value


def phone(form, errors):
    value = text(form, "phone", "Phone", errors)
    digits = sum(character.isdigit() for character in value)
    if "phone" not in errors and not (PHONE.fullmatch(value) and 7 <= digits <= 15):
        errors["phone"] = "Enter a phone number with 7 to 15 digits."
    return value


def new_password(form, errors, required=True):
    """Passwords are kept exactly as typed, spaces included."""
    value = form.get("password", "")
    if not value:
        if required:
            errors["password"] = "Password is required."
    elif len(value) < MIN_PASSWORD_LENGTH:
        errors["password"] = f"Password must have at least {MIN_PASSWORD_LENGTH} characters."
    return value


def iso_date(form, field, label, errors, required=True):
    value = form.get(field, "").strip()
    if not value:
        if required:
            errors[field] = f"{label} is required."
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        errors[field] = f"{label} is not a valid date."
        return None


def clock_time(form, field, label, errors):
    value = form.get(field, "").strip()
    if not value:
        errors[field] = f"{label} is required."
        return None
    try:
        return time.fromisoformat(value).strftime("%H:%M")
    except ValueError:
        errors[field] = f"{label} is not a valid time."
        return None
