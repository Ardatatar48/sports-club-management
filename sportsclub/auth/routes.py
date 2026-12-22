"""Admin login, logout, and the login check that protects every page."""
from flask import flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from ..db import get_db
from . import bp

PUBLIC_ENDPOINTS = {"auth.login", "static"}


@bp.before_app_request
def require_login():
    g.user = None
    if request.endpoint == "static":
        return None
    if "user_id" in session:
        g.user = get_db().execute(
            "SELECT id, username FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()
    if g.user is None and request.endpoint not in PUBLIC_ENDPOINTS:
        return redirect(url_for("auth.login"))
    return None


@bp.route("/login", methods=("GET", "POST"))
def login():
    if g.user:
        return redirect(url_for("dashboard.index"))

    username = ""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        user = get_db().execute(
            "SELECT id, password_hash FROM users WHERE username = ?", (username,)
        ).fetchone()
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("dashboard.index"))
        flash("Wrong username or password.", "error")
    return render_template("auth/login.html", username=username)


@bp.post("/logout")
def logout():
    session.clear()
    flash("You are logged out.", "success")
    return redirect(url_for("auth.login"))
