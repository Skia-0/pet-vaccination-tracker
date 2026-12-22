"""Registration, login and logout for pet owners and veterinarians."""
import sqlite3

from flask import (Blueprint, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db
from .utils import GMAIL_RE, normalize_phone

bp = Blueprint("auth", __name__)


@bp.route("/register", methods=["GET", "POST"])
def register():
    form = {}
    if request.method == "POST":
        form = request.form
        name = form.get("name", "").strip()
        email = form.get("email", "").strip().lower()
        pw = form.get("password", "")
        role = form.get("role", "owner")
        clinic = form.get("clinic", "").strip()
        phone, phone_error = normalize_phone(form.get("phone"))
        if role not in ("owner", "vet"):
            flash("Choose whether you are a pet owner or a veterinarian.", "error")
        elif not name:
            flash("Enter your name.", "error")
        elif not GMAIL_RE.match(email):
            flash("Use a Gmail address ending in @gmail.com.", "error")
        elif phone_error:
            flash(phone_error, "error")
        elif role == "vet" and not clinic:
            flash("Enter the name of your clinic or practice.", "error")
        elif len(pw) < 8:
            flash("Choose a password with at least 8 characters.", "error")
        else:
            try:
                db = get_db()
                cur = db.execute(
                    "INSERT INTO users (name,email,password_hash,phone,role,clinic) "
                    "VALUES (?,?,?,?,?,?)",
                    (name, email, generate_password_hash(pw), phone or None, role,
                     clinic if role == "vet" else None))
                db.commit()
                session.clear()
                session["user_id"] = cur.lastrowid
                return redirect(url_for("pets.dashboard"))
            except sqlite3.IntegrityError:
                flash("That email is already registered. Log in instead.", "error")
    return render_template("register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session["user_id"] = user["id"]
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//")
                            else url_for("pets.dashboard"))
        flash("Wrong email or password.", "error")
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
