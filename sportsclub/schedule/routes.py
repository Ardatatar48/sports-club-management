"""Training Schedule: create, view and cancel sessions, and assign trainers."""
from datetime import datetime

from flask import abort, flash, redirect, render_template, request, url_for

from .. import validation
from ..db import get_db
from . import bp

SESSION_WITH_TRAINER = """
    SELECT s.*, t.full_name AS trainer_name, m.full_name AS member_name
    FROM training_sessions s
    LEFT JOIN trainers t ON t.id = s.trainer_id
    LEFT JOIN members m ON m.id = s.member_id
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


def list_sessions(trainer_id=None, member_id=None):
    """Return (upcoming, past) sessions.

    With trainer_id: only that trainer's. With member_id: the club's sessions and
    that member's private ones, never another member's. With neither: all.
    """
    db = get_db()
    ends_at = "s.session_date || ' ' || s.end_time"
    values = {"now": now_text(), "trainer_id": trainer_id, "member_id": member_id}
    only = ""
    if trainer_id is not None:
        only += " AND s.trainer_id = :trainer_id"
    if member_id is not None:
        only += " AND (s.member_id IS NULL OR s.member_id = :member_id)"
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


def read_session_form(errors):
    """Title, date and times, checked the same way wherever a session is planned."""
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
    return values


def find_clash(planned, trainer_id=None, member_id=None, ignore_id=None):
    """Return a scheduled session of this trainer or member at the same time, or None."""
    return get_db().execute(
        """SELECT title, start_time, end_time FROM training_sessions
           WHERE (trainer_id = ? OR member_id = ?) AND id IS NOT ? AND status = 'Scheduled'
             AND session_date = ? AND start_time < ? AND end_time > ?""",
        (trainer_id, member_id, ignore_id, planned["session_date"],
         planned["end_time"], planned["start_time"]),
    ).fetchone()


@bp.get("/")
def index():
    upcoming, past = list_sessions()
    return render_template("schedule/index.html", upcoming=upcoming, past=past)


@bp.route("/create", methods=("GET", "POST"))
def create():
    values, errors = {}, {}
    if request.method == "POST":
        values = read_session_form(errors)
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
            clash = find_clash(training, trainer_id=selected, ignore_id=session_id)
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
