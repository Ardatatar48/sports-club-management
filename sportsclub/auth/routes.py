"""Login and logout, and the check that decides who may open which page.

There are three roles. The admin may open everything. Members and trainers may
only open their own pages, which are all in the portal module.
"""
from flask import abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from ..db import get_db
from . import bp

PUBLIC_ENDPOINTS = {"auth.login", "static"}

ADMIN = "SELECT id, username, password_hash, 'admin' AS role FROM users"
ACCOUNT = """
    SELECT id, username, password_hash, member_id, trainer_id,
           CASE WHEN member_id IS NULL THEN 'trainer' ELSE 'member' END AS role
    FROM accounts
"""


def logged_in_user():
    if "user_id" in session:
        return get_db().execute(ADMIN + " WHERE id = ?", (session["user_id"],)).fetchone()
    if "account_id" in session:
        return get_db().execute(ACCOUNT + " WHERE id = ?", (session["account_id"],)).fetchone()
    return None


@bp.app_template_global()
def home_endpoint():
    """The first page of the logged-in user."""
    if g.user is None:
        return "auth.login"
    return "dashboard.index" if g.user["role"] == "admin" else "portal.index"


@bp.before_app_request
def check_access():
    g.user = None
    if request.endpoint == "static":
        return None
    g.user = logged_in_user()
    if g.user is None:
        if request.endpoint in PUBLIC_ENDPOINTS:
            return None
        return redirect(url_for("auth.login"))

    # An address that does not exist has no endpoint and becomes a 404 later.
    if request.endpoint is None or request.blueprint == "auth":
        return None
    is_admin = g.user["role"] == "admin"
    if is_admin == (request.blueprint != "portal"):
        return None
    if is_admin or request.endpoint == "dashboard.index":
        return redirect(url_for(home_endpoint()))
    abort(403)


@bp.route("/login", methods=("GET", "POST"))
def login():
    if g.user and request.method == "GET":
        return redirect(url_for(home_endpoint()))

    username = ""
    if request.method == "POST":
        # The Back button can show this form to someone who is still logged in.
        # What they type now decides, so the earlier login ends here.
        session.clear()
        g.user = None
        username = request.form.get("username", "").strip()
        db = get_db()
        user = (
            db.execute(ADMIN + " WHERE username = ?", (username,)).fetchone()
            or db.execute(ACCOUNT + " WHERE username = ?", (username,)).fetchone()
        )
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session["user_id" if user["role"] == "admin" else "account_id"] = user["id"]
            g.user = user
            return redirect(url_for(home_endpoint()))
        flash("Wrong username or password.", "error")
    return render_template("auth/login.html", username=username)


@bp.post("/logout")
def logout():
    session.clear()
    flash("You are logged out.", "success")
    return redirect(url_for("auth.login"))
