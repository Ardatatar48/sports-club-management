"""The pages of members and trainers, and the private trainings between them.

The person is always taken from the login, never from the address, so nobody
can open another person's records.
"""
from datetime import datetime
from functools import wraps

from flask import abort, flash, g, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .. import validation
from ..db import get_db
from ..members.routes import get_member
from ..schedule.routes import (
    find_clash, get_open_session, list_sessions, now_text, read_session_form,
)
from . import bp
from .ai_tips import MAX_ADVICE, TipUnavailable, suggest_advice

REQUESTS = """
    SELECT r.*, m.full_name AS member_name, t.full_name AS trainer_name
    FROM training_requests r
    JOIN members m ON m.id = r.member_id
    JOIN trainers t ON t.id = r.trainer_id
    WHERE r.session_date || ' ' || r.start_time >= ?
"""


def only_for(role):
    def decorator(view):
        @wraps(view)
        def wrapped(**kwargs):
            if g.user["role"] != role:
                abort(403)
            return view(**kwargs)
        return wrapped
    return decorator


def add_private_training(planned, trainer_id, member_id):
    """Return (session id, None), or (None, message) if either person is busy then."""
    clash = find_clash(planned, trainer_id=trainer_id)
    if clash:
        return None, (
            f"You already have {clash['title']} from {clash['start_time']} "
            f"to {clash['end_time']} that day."
        )
    if find_clash(planned, member_id=member_id):
        return None, "This member already has a private training at that time."
    cursor = get_db().execute(
        """INSERT INTO training_sessions
               (title, session_date, start_time, end_time, trainer_id, member_id)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (planned["title"], planned["session_date"], planned["start_time"],
         planned["end_time"], trainer_id, member_id),
    )
    return cursor.lastrowid, None


def check_own_private_training(session_id):
    """404 unless it is a private training of the logged-in trainer."""
    own = get_db().execute(
        "SELECT 1 FROM training_sessions WHERE id = ? AND trainer_id = ? AND member_id IS NOT NULL",
        (session_id, g.user["trainer_id"]),
    ).fetchone()
    if own is None:
        abort(404)


@bp.get("/")
def index():
    if g.user["role"] == "trainer":
        trainer = get_db().execute(
            "SELECT * FROM trainers WHERE id = ?", (g.user["trainer_id"],)
        ).fetchone()
        upcoming, past = list_sessions(trainer["id"])
        requests = get_db().execute(
            REQUESTS + " AND r.trainer_id = ? AND r.status = 'Pending' ORDER BY r.session_date, r.start_time",
            (now_text(), trainer["id"]),
        ).fetchall()
        return render_template(
            "portal/trainer.html", trainer=trainer, upcoming=upcoming, past=past, requests=requests
        )

    member = get_member(g.user["member_id"])
    upcoming, _ = list_sessions(member_id=member["id"])
    requests = get_db().execute(
        REQUESTS + " AND r.member_id = ? ORDER BY r.session_date, r.start_time",
        (now_text(), member["id"]),
    ).fetchall()
    return render_template(
        "portal/member.html", member=member, upcoming=upcoming, requests=requests
    )


@bp.route("/trainings/give", methods=("GET", "POST"))
@only_for("trainer")
def give_training():
    """A trainer plans a private training for one member."""
    db = get_db()
    values, errors = {}, {}
    if request.method == "POST":
        values = read_session_form(errors)
        values["person_id"] = request.form.get("person_id", type=int)
        member = db.execute(
            "SELECT id, full_name FROM members WHERE id = ?", (values["person_id"],)
        ).fetchone()
        if member is None:
            errors["person_id"] = "Choose a member from the list."
        if not errors:
            session_id, problem = add_private_training(values, g.user["trainer_id"], member["id"])
            if problem:
                errors["start_time"] = problem
            else:
                db.commit()
                flash(f"{values['title']} is planned for {member['full_name']}.", "success")
                return redirect(url_for("portal.advice", session_id=session_id))
    people = db.execute(
        "SELECT id, full_name FROM members ORDER BY full_name COLLATE NOCASE"
    ).fetchall()
    return render_template(
        "portal/training_form.html", heading="Give private training", person_label="Member",
        options=[(person["id"], person["full_name"]) for person in people],
        button="Give training", values=values, errors=errors,
    )


@bp.post("/trainings/<int:session_id>/cancel")
@only_for("trainer")
def cancel_training(session_id):
    """Trainers cancel their own private trainings; club sessions stay with the admin."""
    check_own_private_training(session_id)
    training = get_open_session(session_id)
    if training is not None:
        db = get_db()
        db.execute("UPDATE training_sessions SET status = 'Cancelled' WHERE id = ?", (session_id,))
        db.commit()
        flash(f"{training['title']} is cancelled.", "success")
    return redirect(url_for("portal.index"))


@bp.route("/trainings/<int:session_id>/advice", methods=("GET", "POST"))
@only_for("trainer")
def advice(session_id):
    """Advice the member reads before the training. Saving it empty removes it."""
    check_own_private_training(session_id)
    training = get_open_session(session_id)
    if training is None:
        return redirect(url_for("portal.index"))

    text, errors = training["advice"], {}
    if request.method == "POST":
        text = request.form.get("advice", "").replace("\r\n", "\n").strip()
        if len(text) > MAX_ADVICE:
            errors["advice"] = f"Advice can have at most {MAX_ADVICE} characters."
        else:
            db = get_db()
            db.execute("UPDATE training_sessions SET advice = ? WHERE id = ?", (text, session_id))
            db.commit()
            flash(
                f"{training['member_name']} can now read your advice." if text
                else "This training has no advice.", "success",
            )
            return redirect(url_for("portal.index"))
    return render_template(
        "portal/advice.html", training=training, text=text, errors=errors, max_advice=MAX_ADVICE
    )


@bp.post("/trainings/<int:session_id>/tip")
@only_for("trainer")
def tip(session_id):
    """An idea from Qwen for the advice box. Nothing is saved here."""
    check_own_private_training(session_id)
    training = get_db().execute(
        """SELECT s.title, s.start_time, s.end_time, t.specialty
           FROM training_sessions s JOIN trainers t ON t.id = s.trainer_id WHERE s.id = ?""",
        (session_id,),
    ).fetchone()
    start, end = (datetime.strptime(training[key], "%H:%M") for key in ("start_time", "end_time"))
    minutes = int((end - start).total_seconds() // 60)
    try:
        return {"tip": suggest_advice(training["title"], training["specialty"], minutes)}
    except TipUnavailable:
        return {"error": "The AI is not available now. You can write the advice yourself."}, 503


@bp.route("/requests/new", methods=("GET", "POST"))
@only_for("member")
def request_training():
    """A member asks a trainer for a private training."""
    db = get_db()
    values, errors = {}, {}
    if request.method == "POST":
        values = read_session_form(errors)
        values["person_id"] = request.form.get("person_id", type=int)
        trainer = db.execute(
            "SELECT id, full_name FROM trainers WHERE id = ?", (values["person_id"],)
        ).fetchone()
        if trainer is None:
            errors["person_id"] = "Choose a trainer from the list."
        if not errors:
            db.execute(
                """INSERT INTO training_requests
                       (member_id, trainer_id, title, session_date, start_time, end_time)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (g.user["member_id"], trainer["id"], values["title"],
                 values["session_date"], values["start_time"], values["end_time"]),
            )
            db.commit()
            flash(f"Your request is sent to {trainer['full_name']}.", "success")
            return redirect(url_for("portal.index"))
    people = db.execute(
        "SELECT id, full_name, specialty FROM trainers ORDER BY full_name COLLATE NOCASE"
    ).fetchall()
    return render_template(
        "portal/training_form.html", heading="Request training", person_label="Trainer",
        options=[(person["id"], f"{person['full_name']} ({person['specialty']})") for person in people],
        button="Send request", values=values, errors=errors,
    )


@bp.post("/requests/<int:request_id>/<any(accept, decline):answer>")
@only_for("trainer")
def answer_request(request_id, answer):
    db = get_db()
    wanted = db.execute(
        REQUESTS + " AND r.id = ? AND r.trainer_id = ? AND r.status = 'Pending'",
        (now_text(), request_id, g.user["trainer_id"]),
    ).fetchone()
    if wanted is None:
        flash("This request is no longer open.", "error")
        return redirect(url_for("portal.index"))

    if answer == "accept":
        session_id, problem = add_private_training(wanted, wanted["trainer_id"], wanted["member_id"])
        if problem:
            flash(problem, "error")
            return redirect(url_for("portal.index"))
    status = "Accepted" if answer == "accept" else "Declined"
    db.execute("UPDATE training_requests SET status = ? WHERE id = ?", (status, request_id))
    db.commit()
    flash(f"{wanted['member_name']}'s request is {status.lower()}.", "success")
    if answer == "accept":
        return redirect(url_for("portal.advice", session_id=session_id))
    return redirect(url_for("portal.index"))


@bp.route("/password", methods=("GET", "POST"))
def password():
    errors = {}
    if request.method == "POST":
        if not check_password_hash(g.user["password_hash"], request.form.get("current_password", "")):
            errors["current_password"] = "Current password is wrong."
        new_password = validation.new_password(request.form, errors)
        if not errors:
            db = get_db()
            db.execute(
                "UPDATE accounts SET password_hash = ? WHERE id = ?",
                (generate_password_hash(new_password), g.user["id"]),
            )
            db.commit()
            flash("Your password is changed.", "success")
            return redirect(url_for("portal.index"))
    return render_template(
        "portal/password.html", errors=errors, min_password_length=validation.MIN_PASSWORD_LENGTH
    )
