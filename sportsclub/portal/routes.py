"""The pages of members and trainers.

The person is always taken from the login, never from the address, so nobody
can open another person's records.
"""
from flask import flash, g, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .. import validation
from ..db import get_db
from ..members.routes import get_member
from ..schedule.routes import list_sessions
from . import bp


@bp.get("/")
def index():
    if g.user["role"] == "trainer":
        trainer = get_db().execute(
            "SELECT * FROM trainers WHERE id = ?", (g.user["trainer_id"],)
        ).fetchone()
        upcoming, past = list_sessions(trainer["id"])
        return render_template("portal/trainer.html", trainer=trainer, upcoming=upcoming, past=past)

    upcoming, _ = list_sessions()
    return render_template(
        "portal/member.html", member=get_member(g.user["member_id"]), upcoming=upcoming
    )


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
