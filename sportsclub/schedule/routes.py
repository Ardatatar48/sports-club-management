"""Training Schedule: create, view and cancel sessions, and assign trainers."""
from datetime import datetime

from flask import abort, flash, redirect, render_template, request, url_for

from .. import validation
from ..db import get_db
from . import bp

SESSION_WITH_TRAINER = """
    SELECT s.*, t.full_name AS trainer_name
    FROM training_sessions s
    LEFT JOIN trainers t ON t.id = s.trainer_id
"""


def now_text():
    """Current time in the same format as session_date || ' ' || end_time."""
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def get_open_session(session_id):
    """Return a session that can still be changed, or None after a flash message."""
    training = get_db().execute(
        SESSION_WITH_TRAINER + " WHERE s.id = ?", (session_id,)
    ).fetchone()
    if training is None:
        abort(404)
    if training["status"] == "Cancelled":
        flash("This session is already cancelled.", "error")
        return None
    if f"{training['session_date']} {training['end_time']}" <= now_text():
        flash("This session is already over.", "error")
        return None
    return training


def list_sessions(trainer_id=None):
    """Return (upcoming, past) sessions, of one trainer or of the whole club."""
    db = get_db()
    ends_at = "s.session_date || ' ' || s.end_time"
    values = {"now": now_text(), "trainer_id": trainer_id}
    only = "AND s.trainer_id = :trainer_id" if trainer_id is not None else ""
    upcoming = db.execute(
        f"""{SESSION_WITH_TRAINER} WHERE {ends_at} > :now {only}
            ORDER BY s.session_date, s.start_time""",
        values,
    ).fetchall()
    past = db.execute(
        f"""{SESSION_WITH_TRAINER} WHERE {ends_at} <= :now {only}
            ORDER BY s.session_date DESC, s.start_time DESC""",
        values,
    ).fetchall()
    return upcoming, past


@bp.get("/")
def index():
    upcoming, past = list_sessions()
    return render_template("schedule/index.html", upcoming=upcoming, past=past)


@bp.route("/create", methods=("GET", "POST"))
def create():
    values, errors = {}, {}
    if request.method == "POST":
        values = {
            "title": validation.text(request.form, "title", "Title", errors),
            "session_date": validation.iso_date(request.form, "session_date", "Date", errors),
            "start_time": validation.clock_time(request.form, "start_time", "Start time", errors),
            "end_time": validation.clock_time(request.form, "end_time", "End time", errors),
        }
        start, end = values["start_time"], values["end_time"]
        if start and end and end <= start:
            errors["end_time"] = "End time must be after the start time."
        if values["session_date"] and start and f"{values['session_date']} {start}" < now_text():
            errors["session_date"] = "The session cannot start in the past."
        if not errors:
            db = get_db()
            cursor = db.execute(
                """INSERT INTO training_sessions (title, session_date, start_time, end_time)
                   VALUES (:title, :session_date, :start_time, :end_time)""",
                values,
            )
            db.commit()
            flash(f"{values['title']} is on the schedule. You can assign a trainer now.", "success")
            return redirect(url_for("schedule.assign", session_id=cursor.lastrowid))
    return render_template("schedule/form.html", values=values, errors=errors)


@bp.route("/<int:session_id>/assign", methods=("GET", "POST"))
def assign(session_id):
    training = get_open_session(session_id)
    if training is None:
        return redirect(url_for("schedule.index"))

    db = get_db()
    errors = {}
    selected = training["trainer_id"]
    if request.method == "POST":
        selected = request.form.get("trainer_id", type=int)
        trainer = db.execute("SELECT * FROM trainers WHERE id = ?", (selected,)).fetchone()
        if trainer is None:
            errors["trainer_id"] = "Choose a trainer from the list."
        else:
            clash = db.execute(
                """SELECT title, start_time, end_time FROM training_sessions
                   WHERE trainer_id = ? AND id != ? AND status = 'Scheduled'
                     AND session_date = ? AND start_time < ? AND end_time > ?""",
                (selected, session_id, training["session_date"],
                 training["end_time"], training["start_time"]),
            ).fetchone()
            if clash:
                errors["trainer_id"] = (
                    f"{trainer['full_name']} already has {clash['title']} "
                    f"from {clash['start_time']} to {clash['end_time']} that day."
                )
        if not errors:
            db.execute(
                "UPDATE training_sessions SET trainer_id = ? WHERE id = ?", (selected, session_id)
            )
            db.commit()
            flash(f"{trainer['full_name']} is assigned to {training['title']}.", "success")
            return redirect(url_for("schedule.index"))

    trainers = db.execute(
        "SELECT id, full_name, specialty FROM trainers ORDER BY full_name COLLATE NOCASE"
    ).fetchall()
    return render_template(
        "schedule/assign.html", training=training, trainers=trainers, selected=selected, errors=errors
    )


@bp.post("/<int:session_id>/cancel")
def cancel(session_id):
    training = get_open_session(session_id)
    if training is not None:
        db = get_db()
        db.execute("UPDATE training_sessions SET status = 'Cancelled' WHERE id = ?", (session_id,))
        db.commit()
        flash(f"{training['title']} is cancelled.", "success")
    return redirect(url_for("schedule.index"))
