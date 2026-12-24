"""Member Management: register, view, update and delete members."""
import sqlite3
from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for

from .. import validation
from ..db import get_db
from . import bp

MEMBER_WITH_MEMBERSHIP = """
    SELECT m.*, ms.id AS membership_id, ms.start_date, ms.end_date, p.name AS plan_name,
           a.username
    FROM members m
    LEFT JOIN memberships ms ON ms.member_id = m.id
    LEFT JOIN membership_plans p ON p.id = ms.plan_id
    LEFT JOIN accounts a ON a.member_id = m.id
"""


def get_member(member_id):
    member = get_db().execute(
        MEMBER_WITH_MEMBERSHIP + " WHERE m.id = ?", (member_id,)
    ).fetchone()
    if member is None:
        abort(404)
    return member


def read_form():
    errors = {}
    values = {
        "full_name": validation.text(request.form, "full_name", "Full name", errors),
        "email": validation.email(request.form, errors),
        "phone": validation.phone(request.form, errors),
        "birth_date": validation.iso_date(
            request.form, "birth_date", "Birth date", errors, required=False
        ),
    }
    if values["birth_date"] and values["birth_date"] > date.today().isoformat():
        errors["birth_date"] = "Birth date cannot be in the future."
    return values, errors


@bp.get("/")
def index():
    members = get_db().execute(
        MEMBER_WITH_MEMBERSHIP + " ORDER BY m.full_name COLLATE NOCASE"
    ).fetchall()
    return render_template("members/index.html", members=members)


@bp.route("/add", methods=("GET", "POST"))
def add():
    values, errors = {}, {}
    if request.method == "POST":
        values, errors = read_form()
        if not errors:
            db = get_db()
            try:
                cursor = db.execute(
                    """INSERT INTO members (full_name, email, phone, birth_date, joined_on)
                       VALUES (:full_name, :email, :phone, :birth_date, :joined_on)""",
                    {**values, "joined_on": date.today().isoformat()},
                )
                db.commit()
            except sqlite3.IntegrityError:
                errors["email"] = "Another member already uses this email."
            else:
                flash(f"{values['full_name']} is registered.", "success")
                return redirect(url_for("members.view", member_id=cursor.lastrowid))
    return render_template("members/form.html", member=None, values=values, errors=errors)


@bp.get("/<int:member_id>")
def view(member_id):
    return render_template("members/view.html", member=get_member(member_id))


@bp.route("/<int:member_id>/edit", methods=("GET", "POST"))
def edit(member_id):
    member = get_member(member_id)
    values, errors = member, {}
    if request.method == "POST":
        values, errors = read_form()
        if not errors:
            db = get_db()
            try:
                db.execute(
                    """UPDATE members SET full_name = :full_name, email = :email,
                              phone = :phone, birth_date = :birth_date
                       WHERE id = :id""",
                    {**values, "id": member_id},
                )
                db.commit()
            except sqlite3.IntegrityError:
                errors["email"] = "Another member already uses this email."
            else:
                flash(f"{values['full_name']} is updated.", "success")
                return redirect(url_for("members.view", member_id=member_id))
    return render_template("members/form.html", member=member, values=values, errors=errors)


@bp.post("/<int:member_id>/delete")
def delete(member_id):
    member = get_member(member_id)
    db = get_db()
    # The member's membership, login and private trainings are removed with them (ON DELETE CASCADE).
    db.execute("DELETE FROM members WHERE id = ?", (member_id,))
    db.commit()
    flash(f"{member['full_name']} is deleted.", "success")
    return redirect(url_for("members.index"))
