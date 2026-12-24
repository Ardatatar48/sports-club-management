"""Logins for members and trainers. Only the admin creates and removes them."""
import sqlite3

from flask import abort, flash, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

from .. import validation
from ..db import get_db
from . import bp

# role: (table of the person, column in accounts). Never filled from user input.
ROLES = {"member": ("members", "member_id"), "trainer": ("trainers", "trainer_id")}


def get_person_and_account(role, person_id):
    table, column = ROLES[role]
    db = get_db()
    person = db.execute(f"SELECT id, full_name FROM {table} WHERE id = ?", (person_id,)).fetchone()
    if person is None:
        abort(404)
    account = db.execute(
        f"SELECT id, username FROM accounts WHERE {column} = ?", (person_id,)
    ).fetchone()
    return person, account


def person_url(role, person_id):
    if role == "member":
        return url_for("members.view", member_id=person_id)
    return url_for("trainers.index")


@bp.route("/members/<int:person_id>/login", defaults={"role": "member"}, methods=("GET", "POST"))
@bp.route("/trainers/<int:person_id>/login", defaults={"role": "trainer"}, methods=("GET", "POST"))
def edit(role, person_id):
    """Create the login, or change its username or password."""
    person, account = get_person_and_account(role, person_id)
    values, errors = account or {}, {}
    if request.method == "POST":
        values = {"username": validation.text(request.form, "username", "Username", errors)}
        password = validation.new_password(request.form, errors, required=account is None)
        db = get_db()
        if db.execute(
            "SELECT 1 FROM users WHERE username = ? COLLATE NOCASE", (values["username"],)
        ).fetchone():
            errors["username"] = "This username is already used."
        if not errors:
            try:
                if account is None:
                    db.execute(
                        f"""INSERT INTO accounts (username, password_hash, {ROLES[role][1]})
                            VALUES (?, ?, ?)""",
                        (values["username"], generate_password_hash(password), person_id),
                    )
                else:
                    db.execute(
                        "UPDATE accounts SET username = ? WHERE id = ?",
                        (values["username"], account["id"]),
                    )
                    if password:
                        db.execute(
                            "UPDATE accounts SET password_hash = ? WHERE id = ?",
                            (generate_password_hash(password), account["id"]),
                        )
                db.commit()
            except sqlite3.IntegrityError:
                errors["username"] = "This username is already used."
            else:
                flash(f"{person['full_name']} can log in as {values['username']}.", "success")
                return redirect(person_url(role, person_id))
    return render_template(
        "accounts/form.html", person=person, account=account, role=role, values=values,
        errors=errors, back_url=person_url(role, person_id),
        min_password_length=validation.MIN_PASSWORD_LENGTH,
    )


@bp.post("/members/<int:person_id>/login/delete", defaults={"role": "member"})
@bp.post("/trainers/<int:person_id>/login/delete", defaults={"role": "trainer"})
def delete(role, person_id):
    person, account = get_person_and_account(role, person_id)
    if account is not None:
        db = get_db()
        db.execute("DELETE FROM accounts WHERE id = ?", (account["id"],))
        db.commit()
        flash(f"{person['full_name']} can no longer log in.", "success")
    return redirect(person_url(role, person_id))
