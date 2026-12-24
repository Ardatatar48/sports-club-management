"""The pages of members and trainers, and the private trainings between them.

The person is always taken from the login, never from the address, so nobody
can open another person's records.
"""
from datetime import datetime
from functools import wraps

from flask import abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .. import validation
from ..db import get_db
from ..members.routes import get_member
from ..schedule.routes import (
    find_clash, get_open_session, list_sessions, now_text, read_session_form,
)
from . import bp
from .qwen import MAX_ADVICE, QwenUnavailable, find_lesson, suggest_advice, warm_up

REQUESTS = """
    SELECT r.*, m.full_name AS member_name, t.full_name AS trainer_name,
           t.specialty, f.full_name AS forwarded_by_name
    FROM training_requests r
    JOIN members m ON m.id = r.member_id
    JOIN trainers t ON t.id = r.trainer_id
    LEFT JOIN trainers f ON f.id = r.forwarded_by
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
            "portal/trainer.html", trainer=trainer, upcoming=upcoming, past=past, requests=requests,
            trainers_of=trainers_of,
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
    except QwenUnavailable:
        return {"error": "The AI is not available now. You can write the advice yourself."}, 503


@bp.route("/requests/new", methods=("GET", "POST"))
@only_for("member")
def request_training():
    """A member asks a trainer for a private training.

    When the trainer does not teach what is asked, the member first sees who
    does. They can still send the request to the trainer they chose.
    """
    db = get_db()
    values, errors, hint = {}, {}, None
    if request.method == "GET":
        warm_up()
    else:
        values = read_session_form(errors)
        # send_to is a button of the hint; person_id is the list in the form.
        send_to = request.form.get("send_to", type=int)
        values["person_id"] = send_to or request.form.get("person_id", type=int)
        trainer = db.execute(
            "SELECT id, full_name, specialty FROM trainers WHERE id = ?", (values["person_id"],)
        ).fetchone()
        if trainer is None:
            errors["person_id"] = "Choose a trainer from the list."
        if not errors:
            seen = session.get("lesson_check", {}).get("title") == values["title"]
            check = check_lesson(values["title"])
            fits = check is None or same_lesson(check["lesson"], trainer["specialty"])
            if fits or (send_to and seen):
                db.execute(
                    """INSERT INTO training_requests
                           (member_id, trainer_id, title, session_date, start_time, end_time,
                            sport, lesson)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (g.user["member_id"], trainer["id"], values["title"], values["session_date"],
                     values["start_time"], values["end_time"],
                     check and check["sport"], check and check["lesson"]),
                )
                db.commit()
                session.pop("lesson_check", None)
                flash(f"Your request is sent to {trainer['full_name']}.", "success")
                return redirect(url_for("portal.index"))
            hint = {**check, "trainer": trainer, "others": trainers_of(check["lesson"])}
    people = db.execute(
        "SELECT id, full_name, specialty FROM trainers ORDER BY full_name COLLATE NOCASE"
    ).fetchall()
    return render_template(
        "portal/training_form.html", heading="Request training", person_label="Trainer",
        options=[(person["id"], f"{person['full_name']} ({person['specialty']})") for person in people],
        button="Send request", values=values, errors=errors, hint=hint, asks_qwen=True,
    )


def same_lesson(lesson, specialty):
    return lesson is not None and lesson.lower() == specialty.lower()


def trainers_of(lesson, except_id=None):
    if lesson is None:
        return []
    return get_db().execute(
        """SELECT id, full_name, specialty FROM trainers
           WHERE specialty = ? COLLATE NOCASE AND id IS NOT ?
           ORDER BY full_name COLLATE NOCASE""",
        (lesson, except_id),
    ).fetchall()


def ask_lesson(title):
    """Ask Qwen which lesson of the club a title is, or None when it cannot answer."""
    lessons = [row["specialty"] for row in get_db().execute(
        "SELECT specialty FROM trainers GROUP BY specialty COLLATE NOCASE ORDER BY specialty"
    )]
    try:
        sport, lesson = find_lesson(title, lessons)
    except QwenUnavailable:
        return None
    return {"title": title, "sport": sport, "lesson": lesson}


def check_lesson(title):
    """Like ask_lesson, but remembers the answer until the request is sent."""
    if session.get("lesson_check", {}).get("title") != title:
        session["lesson_check"] = ask_lesson(title) or {}
    return session["lesson_check"] or None


def get_open_request(request_id):
    """A request the logged-in trainer can still answer, or None after a flash message."""
    wanted = get_db().execute(
        REQUESTS + " AND r.id = ? AND r.trainer_id = ? AND r.status = 'Pending'",
        (now_text(), request_id, g.user["trainer_id"]),
    ).fetchone()
    if wanted is None:
        flash("This request is no longer open.", "error")
    return wanted


@bp.post("/requests/<int:request_id>/notice/close")
@only_for("member")
def close_notice(request_id):
    """The member has read that their request was forwarded."""
    db = get_db()
    db.execute(
        "UPDATE training_requests SET notice_open = 0 WHERE id = ? AND member_id = ?",
        (request_id, g.user["member_id"]),
    )
    db.commit()
    return redirect(url_for("portal.index"))


@bp.route("/requests/<int:request_id>/forward", methods=("GET", "POST"))
@only_for("trainer")
def forward_request(request_id):
    """Pass a request on to another trainer, who then accepts or declines it."""
    wanted = get_open_request(request_id)
    if wanted is None:
        return redirect(url_for("portal.index"))

    db = get_db()
    me = g.user["trainer_id"]
    others = db.execute(
        """SELECT id, full_name, specialty FROM trainers
           WHERE id != ? ORDER BY full_name COLLATE NOCASE""", (me,)
    ).fetchall()
    errors = {}
    if request.method == "POST":
        selected = request.form.get("trainer_id", type=int)
        chosen = next((person for person in others if person["id"] == selected), None)
        if chosen is None:
            errors["trainer_id"] = "Choose a trainer from the list."
        else:
            db.execute(
                """UPDATE training_requests SET trainer_id = ?, forwarded_by = ?, notice_open = 1
                   WHERE id = ?""",
                (chosen["id"], me, request_id),
            )
            db.commit()
            flash(f"{wanted['member_name']}'s request is forwarded to {chosen['full_name']}.", "success")
            return redirect(url_for("portal.index"))
    elif wanted["sport"] is None:
        # Sent while Qwen was off, or before the site asked it.
        check = ask_lesson(wanted["title"])
        if check:
            db.execute(
                "UPDATE training_requests SET sport = ?, lesson = ? WHERE id = ?",
                (check["sport"], check["lesson"], request_id),
            )
            db.commit()
            wanted = get_open_request(request_id)

    suggested = trainers_of(wanted["lesson"], except_id=me)
    if request.method == "GET":
        selected = suggested[0]["id"] if suggested else None
    return render_template(
        "portal/forward.html", wanted=wanted, others=others, suggested=suggested,
        selected=selected, errors=errors,
    )


@bp.post("/requests/<int:request_id>/<any(accept, decline):answer>")
@only_for("trainer")
def answer_request(request_id, answer):
    wanted = get_open_request(request_id)
    if wanted is None:
        return redirect(url_for("portal.index"))

    db = get_db()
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
