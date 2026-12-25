"""Sports Club Management System: application factory."""
import os
import secrets
from pathlib import Path

from flask import Flask, render_template

from . import db, filters


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        DATABASE=os.path.join(app.instance_path, "sportsclub.sqlite"),
        # Lax stops other sites from submitting our forms with a user's cookie.
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SPORTSCLUB_HTTPS") == "1",
        # Where the AI answers come from (see portal/qwen.py).
        OLLAMA_URL=os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434"),
        QWEN_MODEL=os.environ.get("QWEN_MODEL", "qwen2.5:3b"),
    )
    if test_config:
        app.config.update(test_config)

    os.makedirs(app.instance_path, exist_ok=True)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = _load_secret_key(Path(app.instance_path))

    db.init_app(app)
    filters.init_app(app)
    if os.path.exists(app.config["DATABASE"]):
        # Adds tables and columns that are new in this version to an older database.
        with app.app_context():
            db.init_db()

    @app.before_request
    def prepare_first_run():
        """Without a database, start with the demo records and logins.

        Never on a published site, because the demo passwords are public.
        """
        if not app.config["SESSION_COOKIE_SECURE"] and not os.path.exists(app.config["DATABASE"]):
            db.init_db()
            db.seed_demo()
            db.set_demo_logins()

    # One Blueprint per module, each in its own folder.
    from . import accounts, auth, dashboard, members, memberships, portal, schedule, trainers

    app.register_blueprint(auth.bp)
    app.register_blueprint(dashboard.bp)
    app.register_blueprint(members.bp, url_prefix="/members")
    app.register_blueprint(trainers.bp, url_prefix="/trainers")
    app.register_blueprint(schedule.bp, url_prefix="/schedule")
    app.register_blueprint(memberships.bp, url_prefix="/memberships")

    app.register_blueprint(accounts.bp)
    app.register_blueprint(portal.bp, url_prefix="/my")

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("403.html"), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("404.html"), 404

    return app


def _load_secret_key(instance_path):
    """Use SECRET_KEY from the environment, or a random key kept in instance/."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    key_file = instance_path / "secret_key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32), encoding="ascii")
    return key_file.read_text(encoding="ascii").strip()
