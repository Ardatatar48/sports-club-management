"""Trainer Management: add, list and update trainers.

Assigning a trainer to a session is in the schedule module.
"""
import sqlite3
from datetime import datetime

from flask import abort, flash, redirect, render_template, request, url_for

from .. import validation
from ..db import get_db
from . import bp


def read_form():
    errors = {}
    values = {
        "full_name": validation.text(request.form, "full_name", "Full name", errors),
        "specialty": validation.text(request.form, "specialty", "Specialty", errors),
        "email": validation.email(request.form, errors),
        "phone": validation.phone(request.form, errors),
    }
    return values, errors


@bp.get("/")
def index():
    trainers = get_db().execute(
        """SELECT t.*, COUNT(s.id) AS upcoming_sessions, a.username
           FROM trainers t
           LEFT JOIN training_sessions s
                  ON s.trainer_id = t.id AND s.status = 'Scheduled'
                 AND s.session_date || ' ' || s.end_time > ?
           LEFT JOIN accounts a ON a.trainer_id = t.id
           GROUP BY t.id
           ORDER BY t.full_name COLLATE NOCASE""",
        (datetime.now().strftime("%Y-%m-%d %H:%M"),),
    ).fetchall()
    return render_template("trainers/index.html", trainers=trainers)


@bp.route("/add", methods=("GET", "POST"))
def add():
    values, errors = {}, {}
    if request.method == "POST":
        values, errors = read_form()
        if not errors:
            db = get_db()
            try:
                db.execute(
                    """INSERT INTO trainers (full_name, specialty, email, phone)
                       VALUES (:full_name, :specialty, :email, :phone)""",
                    values,
                )
                db.commit()
            except sqlite3.IntegrityError:
                errors["email"] = "Another trainer already uses this email."
            else:
                flash(f"{values['full_name']} is added.", "success")
                return redirect(url_for("trainers.index"))
    return render_template("trainers/form.html", trainer=None, values=values, errors=errors)


@bp.route("/<int:trainer_id>/edit", methods=("GET", "POST"))
def edit(trainer_id):
    db = get_db()
    trainer = db.execute("SELECT * FROM trainers WHERE id = ?", (trainer_id,)).fetchone()
    if trainer is None:
        abort(404)

    values, errors = trainer, {}
    if request.method == "POST":
        values, errors = read_form()
        if not errors:
            try:
                db.execute(
                    """UPDATE trainers SET full_name = :full_name, specialty = :specialty,
                              email = :email, phone = :phone
                       WHERE id = :id""",
                    {**values, "id": trainer_id},
                )
                db.commit()
            except sqlite3.IntegrityError:
                errors["email"] = "Another trainer already uses this email."
            else:
                flash(f"{values['full_name']} is updated.", "success")
                return redirect(url_for("trainers.index"))
    return render_template("trainers/form.html", trainer=trainer, values=values, errors=errors)
