"""PetVax - Pet Management System (Flask + SQLite + Tailwind CSS)."""
import os
import secrets
from datetime import date

from flask import Flask, abort, g, render_template, request, session

from . import appointments, auth, guides, notifications, pets
from .cli import register_cli
from .db import close_db, get_db, init_db
from .utils import (SPECIES, age_text, fmt_date, fmt_datetime, fmt_stamp_time,
                    plural_days, stamp_parts, vet_label)


def create_app(config=None):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    app = Flask(__name__, template_folder=os.path.join(root, "templates"),
                static_folder=os.path.join(root, "static"))
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-change-me"),
        DATABASE=os.environ.get("DATABASE", os.path.join(root, "petvax.db")),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if config:
        app.config.update(config)
    init_db(app.config["DATABASE"])
    app.teardown_appcontext(close_db)

    for module in (auth, pets, appointments, notifications, guides):
        app.register_blueprint(module.bp)
    register_cli(app)

    app.jinja_env.globals.update(age_text=age_text, vet_label=vet_label, species_list=SPECIES)
    app.jinja_env.filters.update(fmt_date=fmt_date, fmt_datetime=fmt_datetime,
                                 fmt_stamp_time=fmt_stamp_time, stamp=stamp_parts,
                                 plural_days=plural_days)

    @app.before_request
    def load_user():
        g.user = None
        if "user_id" in session:
            g.user = get_db().execute("SELECT * FROM users WHERE id=?",
                                      (session["user_id"],)).fetchone()
            if g.user is None:
                session.clear()

    @app.before_request
    def csrf_protect():
        if request.method == "POST":
            sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token")
            if not session.get("_csrf") or sent != session["_csrf"]:
                abort(400, "Invalid or missing CSRF token")

    @app.context_processor
    def inject_globals():
        if "_csrf" not in session:
            session["_csrf"] = secrets.token_hex(16)
        unread = 0
        if g.user:
            unread = notifications.unread_count(g.user["id"])
        return {"csrf_token": session["_csrf"], "current_user": g.user, "unread": unread,
                "today": date.today().isoformat()}

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        return resp

    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(400)
    def error_page(err):
        text = {400: ("Something went wrong with that request.", "Go back, refresh the page and try again."),
                403: ("You do not have access to that.", "This action is not available for your account."),
                404: ("We could not find that page.", "It may have been deleted, or it may belong to someone else.")}
        title, hint = text[err.code]
        return render_template("error.html", title=title, hint=hint), err.code

    return app
