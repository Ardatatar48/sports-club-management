"""SQLite connection and the command line helpers that prepare the database."""
import sqlite3
from datetime import date, timedelta

import click
from flask import current_app, g
from werkzeug.security import generate_password_hash

from .validation import MIN_PASSWORD_LENGTH

# Columns that older databases do not have yet: (table, column, definition).
ADDED_COLUMNS = [
    ("training_sessions", "member_id", "INTEGER REFERENCES members (id) ON DELETE CASCADE"),
    ("training_sessions", "advice", "TEXT NOT NULL DEFAULT ''"),
    ("training_requests", "sport", "TEXT"),
    ("training_requests", "lesson", "TEXT"),
    ("training_requests", "forwarded_by", "INTEGER REFERENCES trainers (id)"),
    ("training_requests", "notice_open", "INTEGER NOT NULL DEFAULT 0"),
]

# Easy logins for trying the site on your own computer. Never use them online.
DEMO_PASSWORD = "admin"
DEMO_LOGINS = [
    # (username, table, column in accounts, email of the demo person)
    ("deniz", "members", "member_id", "deniz.aksoy@example.com"),
    ("burak", "trainers", "trainer_id", "burak.sezer@example.com"),
    ("naz", "trainers", "trainer_id", "naz.erden@example.com"),
    ("can", "trainers", "trainer_id", "can.tunali@example.com"),
]


def get_db():
    """Return this request's connection, opening it on first use."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def init_db():
    """Create missing tables and columns. Existing data is kept."""
    db = get_db()
    with current_app.open_resource("schema.sql") as schema:
        db.executescript(schema.read().decode("utf-8"))
    for table, column, definition in ADDED_COLUMNS:
        existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    db.commit()


def set_admin(username, password):
    """Create the admin account, or replace it if there already is one."""
    db = get_db()
    db.execute(
        "INSERT OR REPLACE INTO users (id, username, password_hash) VALUES (1, ?, ?)",
        (username, generate_password_hash(password)),
    )
    db.commit()


def seed_demo():
    """Fill an empty database with made-up records for a demo."""
    db = get_db()
    today = date.today()

    def day(offset):
        return (today + timedelta(days=offset)).isoformat()

    db.executemany(
        "INSERT INTO membership_plans (id, name, period, duration_days, price) VALUES (?, ?, ?, ?, ?)",
        [
            (1, "Monthly", "Monthly", 30, 1200),
            (2, "3-Month", "3-Month", 90, 3200),
            (3, "Yearly", "Yearly", 365, 11000),
        ],
    )
    db.executemany(
        "INSERT INTO members (id, full_name, email, phone, birth_date, joined_on) VALUES (?, ?, ?, ?, ?, ?)",
        [
            (1, "Deniz Aksoy", "deniz.aksoy@example.com", "0533 000 00 01", "1998-04-12", day(-200)),
            (2, "Elif Karaca", "elif.karaca@example.com", "0533 000 00 02", "2001-09-30", day(-95)),
            (3, "Mert Yalın", "mert.yalin@example.com", "0533 000 00 03", None, day(-60)),
            (4, "Selin Oral", "selin.oral@example.com", "0533 000 00 04", "1995-01-22", day(-25)),
            (5, "Kerem Uslu", "kerem.uslu@example.com", "0533 000 00 05", "2003-07-08", day(-2)),
        ],
    )
    db.executemany(
        "INSERT INTO memberships (member_id, plan_id, start_date, end_date) VALUES (?, ?, ?, ?)",
        [
            (1, 3, day(-200), day(165)),
            (2, 2, day(-95), day(-5)),
            (3, 2, day(-60), day(30)),
            (4, 1, day(-25), day(5)),
        ],
    )
    db.executemany(
        "INSERT INTO trainers (id, full_name, specialty, email, phone) VALUES (?, ?, ?, ?, ?)",
        [
            (1, "Burak Sezer", "Basketball", "burak.sezer@example.com", "0542 000 00 01"),
            (2, "Naz Erden", "Swimming", "naz.erden@example.com", "0542 000 00 02"),
            (3, "Can Tunalı", "Fitness", "can.tunali@example.com", "0542 000 00 03"),
        ],
    )
    db.executemany(
        """INSERT INTO training_sessions
               (title, session_date, start_time, end_time, trainer_id, status)
           VALUES (?, ?, ?, ?, ?, ?)""",
        [
            ("Basketball basics", day(-3), "18:00", "19:30", 1, "Scheduled"),
            ("Morning swim", day(1), "08:00", "09:00", 2, "Scheduled"),
            ("Basketball team practice", day(1), "18:00", "20:00", 1, "Scheduled"),
            ("Strength training", day(2), "17:00", "18:00", None, "Scheduled"),
            ("Swimming technique", day(4), "10:00", "11:30", 2, "Cancelled"),
        ],
    )
    db.commit()


def set_demo_logins():
    """Set the admin and the demo people to DEMO_PASSWORD. Returns the usernames."""
    db = get_db()
    set_admin("admin", DEMO_PASSWORD)
    usernames = ["admin"]
    for username, table, column, email in DEMO_LOGINS:
        person = db.execute(f"SELECT id FROM {table} WHERE email = ?", (email,)).fetchone()
        if person is None:
            continue
        db.execute(f"DELETE FROM accounts WHERE username = ? OR {column} = ?", (username, person["id"]))
        db.execute(
            f"INSERT INTO accounts (username, password_hash, {column}) VALUES (?, ?, ?)",
            (username, generate_password_hash(DEMO_PASSWORD), person["id"]),
        )
        usernames.append(username)
    db.commit()
    return usernames


@click.command("init-db")
def init_db_command():
    """Create the database tables."""
    init_db()
    click.echo("Database is ready.")


@click.command("create-admin")
@click.option("--username", prompt=True)
@click.password_option()
def create_admin_command(username, password):
    """Set the admin username and password."""
    username = username.strip()
    if not username:
        raise click.ClickException("Username cannot be empty.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise click.ClickException(f"Password must have at least {MIN_PASSWORD_LENGTH} characters.")
    init_db()
    if get_db().execute("SELECT 1 FROM accounts WHERE username = ?", (username,)).fetchone():
        raise click.ClickException("A member or trainer already uses this username.")
    set_admin(username, password)
    click.echo(f"Admin account '{username}' saved.")


@click.command("seed-demo")
def seed_demo_command():
    """Add demo records and logins to an empty database."""
    init_db()
    db = get_db()
    for table in ("members", "trainers", "membership_plans", "training_sessions"):
        if db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
            raise click.ClickException("The database already has records, so nothing was added.")
    seed_demo()
    click.echo("Demo records added.")
    show_demo_logins(set_demo_logins())


@click.command("demo-logins")
def demo_logins_command():
    """Reset the admin and demo logins to the demo password. Not for a published site."""
    init_db()
    show_demo_logins(set_demo_logins())


def show_demo_logins(usernames):
    click.echo(f"You can log in as {', '.join(usernames)}. The password of each is: {DEMO_PASSWORD}")
    click.echo("Only for your own computer. On a published site, run create-admin instead.")


def init_app(app):
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)
    app.cli.add_command(create_admin_command)
    app.cli.add_command(seed_demo_command)
    app.cli.add_command(demo_logins_command)
