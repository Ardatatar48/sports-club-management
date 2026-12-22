"""Copy this into the WSGI file on PythonAnywhere (Web tab) and set your username."""
import os
import sys
import time

PROJECT = "/home/YOUR_USERNAME/sports-club-management"

os.environ["SPORTSCLUB_HTTPS"] = "1"
# The server clock is UTC. Sessions and end dates must follow local time.
os.environ["TZ"] = "Europe/Istanbul"
time.tzset()

sys.path.insert(0, PROJECT)

from app import app as application  # noqa: E402,F401
