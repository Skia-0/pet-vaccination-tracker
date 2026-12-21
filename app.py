"""PetVax - Pet Vaccination Tracker (Flask + SQLite).

Run:
    pip install -r requirements.txt
    python app.py                      # http://127.0.0.1:5000
Reminders (run daily via cron / Task Scheduler / PythonAnywhere task):
    flask --app app send-reminders
"""
import os
import re
import secrets
import smtplib
import sqlite3
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from functools import wraps

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-change-me")
DATABASE = os.environ.get("DATABASE", os.path.join(app.root_path, "petvax.db"))
DUE_SOON_DAYS = 30
GMAIL_RE = re.compile(r"^[a-z0-9][a-z0-9._+-]*@gmail\.com$")

# Typical booster intervals in days, used only to PRE-FILL the "next due" field.
# The vet's actual schedule always wins; the user can overwrite the date.
VACCINE_PRESETS = {
    "Dog": {"Rabies": 365, "DHPP (Distemper/Parvo)": 365, "Leptospirosis": 365,
            "Bordetella (Kennel cough)": 365, "Canine Influenza": 365},
    "Cat": {"Rabies": 365, "FVRCP": 365, "FeLV (Feline Leukaemia)": 365},
    "Other": {"Rabies": 365},
}
SPECIES = list(VACCINE_PRESETS)


# ---------- database ----------
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    phone TEXT
);
CREATE TABLE IF NOT EXISTS pets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    species TEXT NOT NULL,
    breed TEXT,
    sex TEXT,
    birth_date TEXT,
    microchip TEXT,
    notes TEXT
);
CREATE TABLE IF NOT EXISTS vaccinations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pet_id INTEGER NOT NULL REFERENCES pets(id) ON DELETE CASCADE,
    vaccine TEXT NOT NULL,
    date_given TEXT NOT NULL,
    next_due TEXT,
    vet TEXT,
    batch TEXT,
    notes TEXT
);
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Create tables, and upgrade databases made by an earlier version."""
    db = sqlite3.connect(DATABASE)
    db.executescript(SCHEMA)
    user_cols = {row[1] for row in db.execute("PRAGMA table_info(users)")}
    if "phone" not in user_cols:
        db.execute("ALTER TABLE users ADD COLUMN phone TEXT")
    db.commit()
    db.close()


# ---------- helpers ----------
def parse_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def plural_days(n):
    return f"{n} day" if n == 1 else f"{n} days"


def status_for(next_due):
    """Return (key, label) for a next-due date string."""
    d = parse_date(next_due)
    if d is None:
        return "none", "No due date"
    today = date.today()
    if d < today:
        return "overdue", f"Overdue by {plural_days((today - d).days)}"
    if d == today:
        return "soon", "Due today"
    if d <= today + timedelta(days=DUE_SOON_DAYS):
        return "soon", f"Due in {plural_days((d - today).days)}"
    return "ok", "Up to date"


def normalize_phone(raw):
    """Return (phone, error). Empty input is fine: the phone is optional.

    Accepts Ghana local numbers (0241234567), Ghana without the plus
    (233241234567) and international numbers (+233 24 123 4567, +44...).
    Everything is stored in +international form.
    """
    raw = (raw or "").strip()
    if not raw:
        return "", None
    digits = re.sub(r"[\s\-().]", "", raw)
    if re.fullmatch(r"0\d{9}", digits):
        return "+233" + digits[1:], None
    if re.fullmatch(r"233\d{9}", digits):
        return "+" + digits, None
    if re.fullmatch(r"\+\d{8,15}", digits):
        return digits, None
    return None, "That phone number does not look right. Use 0241234567 or +233241234567."


def current_vaccines(pet_id):
    """Latest record per vaccine name - a newer dose supersedes older ones."""
    rows = get_db().execute(
        "SELECT * FROM vaccinations WHERE pet_id=? ORDER BY date_given DESC, id DESC",
        (pet_id,)).fetchall()
    seen, latest = set(), []
    for r in rows:
        key = r["vaccine"].strip().lower()
        if key in seen:
            continue
        seen.add(key)
        skey, slabel = status_for(r["next_due"])
        latest.append({**dict(r), "status": skey, "status_label": slabel})
    return latest


def pet_summary(pet_id):
    """Worst status across a pet's current vaccines."""
    order = {"overdue": 0, "soon": 1, "ok": 2, "none": 3}
    vaccines = current_vaccines(pet_id)
    if not vaccines:
        return "empty", "No vaccinations yet", vaccines
    worst = min(vaccines, key=lambda v: order[v["status"]])["status"]
    label = {"overdue": "Overdue", "soon": "Due soon", "ok": "Up to date",
             "none": "No due dates"}[worst]
    return worst, label, vaccines


def age_text(birth):
    b = parse_date(birth)
    if not b:
        return ""
    months = (date.today().year - b.year) * 12 + date.today().month - b.month
    if date.today().day < b.day:
        months -= 1
    months = max(months, 0)
    y, m = divmod(months, 12)
    return f"{y}y {m}m" if y else f"{m} month(s)"


def fmt_date(value):
    d = parse_date(value)
    return f"{d.day} {d.strftime('%b %Y')}" if d else "-"


def stamp_parts(value):
    d = parse_date(value)
    if not d:
        return {"day": "--", "mon": "", "year": ""}
    return {"day": f"{d.day:02d}", "mon": d.strftime("%b"), "year": d.year}


app.jinja_env.globals.update(age_text=age_text)
app.jinja_env.filters["fmt_date"] = fmt_date
app.jinja_env.filters["stamp"] = stamp_parts


# ---------- auth + CSRF ----------
def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if "user_id" not in session:
            return redirect(url_for("login", next=request.path))
        return view(*a, **kw)
    return wrapped


@app.before_request
def csrf_protect():
    if request.method == "POST":
        token = session.get("_csrf")
        if not token or token != request.form.get("_csrf"):
            abort(400, "Invalid or missing CSRF token")


@app.context_processor
def inject_globals():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    user = None
    if "user_id" in session:
        user = get_db().execute("SELECT id, name FROM users WHERE id=?",
                                (session["user_id"],)).fetchone()
    return {"csrf_token": session["_csrf"], "current_user": user,
            "today": date.today().isoformat()}


def own_pet_or_404(pet_id):
    pet = get_db().execute("SELECT * FROM pets WHERE id=? AND user_id=?",
                           (pet_id, session["user_id"])).fetchone()
    if pet is None:
        abort(404)
    return pet


@app.route("/register", methods=["GET", "POST"])
def register():
    form = {}
    if request.method == "POST":
        form = request.form
        name = form.get("name", "").strip()
        email = form.get("email", "").strip().lower()
        pw = form.get("password", "")
        phone, phone_error = normalize_phone(form.get("phone"))
        if not name:
            flash("Enter your name.", "error")
        elif not GMAIL_RE.match(email):
            flash("Use a Gmail address ending in @gmail.com.", "error")
        elif phone_error:
            flash(phone_error, "error")
        elif len(pw) < 8:
            flash("Choose a password with at least 8 characters.", "error")
        else:
            try:
                db = get_db()
                cur = db.execute(
                    "INSERT INTO users (name,email,password_hash,phone) VALUES (?,?,?,?)",
                    (name, email, generate_password_hash(pw), phone or None))
                db.commit()
                session.clear()
                session["user_id"] = cur.lastrowid
                return redirect(url_for("dashboard"))
            except sqlite3.IntegrityError:
                flash("That email is already registered. Log in instead.", "error")
    return render_template("register.html", form=form)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session["user_id"] = user["id"]
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//")
                            else url_for("dashboard"))
        flash("Wrong email or password.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------- pages ----------
@app.route("/")
@login_required
def dashboard():
    pets = get_db().execute("SELECT * FROM pets WHERE user_id=? ORDER BY name",
                            (session["user_id"],)).fetchall()
    cards, attention = [], []
    for p in pets:
        key, label, vaccines = pet_summary(p["id"])
        cards.append({"pet": p, "status": key, "label": label, "count": len(vaccines)})
        for v in vaccines:
            if v["status"] in ("overdue", "soon"):
                attention.append({"pet": p, **v})
    attention.sort(key=lambda v: v["next_due"])
    overdue = sum(1 for v in attention if v["status"] == "overdue")
    return render_template("dashboard.html", cards=cards, attention=attention,
                           overdue=overdue, soon=len(attention) - overdue)


def pet_from_form():
    f = request.form
    return (f.get("name", "").strip(), f.get("species", "Other"), f.get("breed", "").strip(),
            f.get("sex", ""), f.get("birth_date") or None, f.get("microchip", "").strip(),
            f.get("notes", "").strip())


@app.route("/pets/new", methods=["GET", "POST"])
@login_required
def pet_new():
    if request.method == "POST":
        data = pet_from_form()
        if not data[0] or data[1] not in SPECIES:
            flash("Pet name and species are required.", "error")
        else:
            db = get_db()
            cur = db.execute(
                "INSERT INTO pets (user_id,name,species,breed,sex,birth_date,microchip,notes)"
                " VALUES (?,?,?,?,?,?,?,?)", (session["user_id"], *data))
            db.commit()
            return redirect(url_for("pet_detail", pet_id=cur.lastrowid))
    return render_template("pet_form.html", pet=None, species=SPECIES)


@app.route("/pets/<int:pet_id>")
@login_required
def pet_detail(pet_id):
    pet = own_pet_or_404(pet_id)
    key, label, current = pet_summary(pet_id)
    history = get_db().execute(
        "SELECT * FROM vaccinations WHERE pet_id=? ORDER BY date_given DESC, id DESC",
        (pet_id,)).fetchall()
    return render_template("pet_detail.html", pet=pet, status=key, label=label,
                           current=current, history=history)


@app.route("/pets/<int:pet_id>/passport")
@login_required
def pet_passport(pet_id):
    pet = own_pet_or_404(pet_id)
    owner = get_db().execute("SELECT name, email, phone FROM users WHERE id=?",
                             (session["user_id"],)).fetchone()
    history = get_db().execute(
        "SELECT * FROM vaccinations WHERE pet_id=? ORDER BY date_given DESC, id DESC",
        (pet_id,)).fetchall()
    return render_template("passport.html", pet=pet, owner=owner, history=history)


@app.route("/pets/<int:pet_id>/edit", methods=["GET", "POST"])
@login_required
def pet_edit(pet_id):
    pet = own_pet_or_404(pet_id)
    if request.method == "POST":
        data = pet_from_form()
        if not data[0] or data[1] not in SPECIES:
            flash("Pet name and species are required.", "error")
        else:
            db = get_db()
            db.execute("UPDATE pets SET name=?,species=?,breed=?,sex=?,birth_date=?,"
                       "microchip=?,notes=? WHERE id=?", (*data, pet_id))
            db.commit()
            return redirect(url_for("pet_detail", pet_id=pet_id))
    return render_template("pet_form.html", pet=pet, species=SPECIES)


@app.route("/pets/<int:pet_id>/delete", methods=["POST"])
@login_required
def pet_delete(pet_id):
    own_pet_or_404(pet_id)
    db = get_db()
    db.execute("DELETE FROM pets WHERE id=?", (pet_id,))
    db.commit()
    flash("Pet and its records deleted.", "ok")
    return redirect(url_for("dashboard"))


def vax_from_form():
    f = request.form
    vaccine = f.get("vaccine", "").strip()
    given = parse_date(f.get("date_given"))
    due = parse_date(f.get("next_due"))
    error = None
    if not vaccine or not given:
        error = "Vaccine name and date given are required."
    elif given > date.today():
        error = "Date given cannot be in the future."
    elif due and due < given:
        error = "Next due date cannot be before the date given."
    return error, (vaccine, given.isoformat() if given else None,
                   due.isoformat() if due else None, f.get("vet", "").strip(),
                   f.get("batch", "").strip(), f.get("notes", "").strip())


@app.route("/pets/<int:pet_id>/vaccinations/new", methods=["GET", "POST"])
@login_required
def vax_new(pet_id):
    pet = own_pet_or_404(pet_id)
    if request.method == "POST":
        error, data = vax_from_form()
        if error:
            flash(error, "error")
        else:
            db = get_db()
            cur = db.execute(
                "INSERT INTO vaccinations (pet_id,vaccine,date_given,next_due,vet,"
                "batch,notes) VALUES (?,?,?,?,?,?,?)", (pet_id, *data))
            db.commit()
            # The #v<id> anchor lets the page "press" the new stamp (CSS :target).
            return redirect(url_for("pet_detail", pet_id=pet_id) + f"#v{cur.lastrowid}")
    return render_template("vax_form.html", pet=pet, vax=None,
                           presets=VACCINE_PRESETS.get(pet["species"], {}))


@app.route("/vaccinations/<int:vax_id>/edit", methods=["GET", "POST"])
@login_required
def vax_edit(vax_id):
    db = get_db()
    vax = db.execute("SELECT v.* FROM vaccinations v JOIN pets p ON p.id=v.pet_id "
                     "WHERE v.id=? AND p.user_id=?", (vax_id, session["user_id"])).fetchone()
    if vax is None:
        abort(404)
    pet = own_pet_or_404(vax["pet_id"])
    if request.method == "POST":
        error, data = vax_from_form()
        if error:
            flash(error, "error")
        else:
            db.execute("UPDATE vaccinations SET vaccine=?,date_given=?,next_due=?,vet=?,"
                       "batch=?,notes=? WHERE id=?", (*data, vax_id))
            db.commit()
            return redirect(url_for("pet_detail", pet_id=pet["id"]) + f"#v{vax_id}")
    return render_template("vax_form.html", pet=pet, vax=vax,
                           presets=VACCINE_PRESETS.get(pet["species"], {}))


@app.route("/vaccinations/<int:vax_id>/delete", methods=["POST"])
@login_required
def vax_delete(vax_id):
    db = get_db()
    vax = db.execute("SELECT v.* FROM vaccinations v JOIN pets p ON p.id=v.pet_id "
                     "WHERE v.id=? AND p.user_id=?", (vax_id, session["user_id"])).fetchone()
    if vax is None:
        abort(404)
    db.execute("DELETE FROM vaccinations WHERE id=?", (vax_id,))
    db.commit()
    return redirect(url_for("pet_detail", pet_id=vax["pet_id"]))


# ---------- reminders ----------
@app.cli.command("send-reminders")
def send_reminders():
    """Email each owner their overdue / due-soon vaccines.

    Set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, SMTP_FROM to send real mail;
    without SMTP_HOST the reminders are printed instead (safe for testing).
    """
    init_db()
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    with app.app_context():
        g.db = db
        for u in db.execute("SELECT * FROM users").fetchall():
            lines = []
            for p in db.execute("SELECT * FROM pets WHERE user_id=?", (u["id"],)):
                for v in current_vaccines(p["id"]):
                    if v["status"] in ("overdue", "soon"):
                        lines.append(f"- {p['name']}: {v['vaccine']} - {v['status_label']} "
                                     f"(due {v['next_due']})")
            if not lines:
                continue
            body = f"Hello {u['name']},\n\nVaccination reminders:\n" + "\n".join(lines)
            host = os.environ.get("SMTP_HOST")
            if not host:
                print(f"--- would email {u['email']} ---\n{body}\n")
                continue
            msg = EmailMessage()
            msg["Subject"], msg["To"] = "Pet vaccination reminder", u["email"]
            msg["From"] = os.environ.get("SMTP_FROM", os.environ.get("SMTP_USER", ""))
            msg.set_content(body)
            with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", 587))) as s:
                s.starttls()
                s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
                s.send_message(msg)
            print(f"sent to {u['email']}")


init_db()

if __name__ == "__main__":
    app.run(debug=True)
