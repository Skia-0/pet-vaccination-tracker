"""Small shared helpers: dates, validation, status logic, access control."""
import re
from datetime import date, datetime, timedelta
from functools import wraps

from flask import abort, g, redirect, request, url_for

from .db import get_db

DUE_SOON_DAYS = 30
GMAIL_RE = re.compile(r"^[a-z0-9][a-z0-9._+-]*@gmail\.com$")

# Typical booster intervals in days, used only to PRE-FILL "next due".
# The vet's actual schedule always wins; the user can overwrite the date.
VACCINE_PRESETS = {
    "Dog": {"Rabies": 365, "DHPP (Distemper/Parvo)": 365, "Leptospirosis": 365,
            "Bordetella (Kennel cough)": 365, "Canine Influenza": 365},
    "Cat": {"Rabies": 365, "FVRCP": 365, "FeLV (Feline Leukaemia)": 365},
    "Other": {"Rabies": 365},
}
SPECIES = list(VACCINE_PRESETS)
MEDICAL_CATEGORIES = ["Check-up", "Illness", "Injury", "Treatment", "Surgery",
                      "Lab test", "Allergy", "Medication", "Dental", "Other"]


# ---------- dates ----------
def now():
    return datetime.now().replace(microsecond=0)


def parse_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def parse_datetime(value):
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M")
    except (TypeError, ValueError):
        return None


def parse_time(value):
    try:
        return datetime.strptime(value, "%H:%M").strftime("%H:%M")
    except (TypeError, ValueError):
        return None


def plural_days(n):
    return f"{n} day" if n == 1 else f"{n} days"


def fmt_date(value):
    d = parse_date(value)
    return f"{d.day} {d.strftime('%b %Y')}" if d else "-"


def fmt_datetime(value):
    dt = parse_datetime(value)
    return f"{dt.strftime('%a')} {dt.day} {dt.strftime('%b %Y, %H:%M')}" if dt else "-"


def fmt_stamp_time(value):
    """created_at -> 'DD Mon, HH:MM' for message bubbles and notifications."""
    try:
        dt = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return ""
    return f"{dt.day} {dt.strftime('%b, %H:%M')}"


def stamp_parts(value):
    d = parse_date(value)
    if not d:
        return {"day": "--", "mon": "", "year": ""}
    return {"day": f"{d.day:02d}", "mon": d.strftime("%b"), "year": d.year}


def age_text(birth):
    b = parse_date(birth)
    if not b:
        return ""
    months = (date.today().year - b.year) * 12 + date.today().month - b.month
    if date.today().day < b.day:
        months -= 1
    y, m = divmod(max(months, 0), 12)
    return f"{y}y {m}m" if y else f"{m} month(s)"


# ---------- validation ----------
def normalize_phone(raw):
    """Return (phone, error). Empty input is fine: the phone is optional.

    Accepts Ghana local numbers (0241234567), Ghana without the plus
    (233241234567) and international numbers (+233 24 123 4567).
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


def parse_weight(raw):
    """Return (kg or None, error)."""
    raw = (raw or "").strip()
    if not raw:
        return None, None
    try:
        kg = float(raw)
    except ValueError:
        return None, "Weight must be a number in kilograms."
    if not 0 < kg < 500:
        return None, "Weight must be between 0 and 500 kg."
    return round(kg, 2), None


# ---------- vaccination status ----------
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
    """Worst vaccination status across a pet's current vaccines."""
    order = {"overdue": 0, "soon": 1, "ok": 2, "none": 3}
    vaccines = current_vaccines(pet_id)
    if not vaccines:
        return "empty", "No vaccinations yet", vaccines
    worst = min(vaccines, key=lambda v: order[v["status"]])["status"]
    label = {"overdue": "Overdue", "soon": "Due soon", "ok": "Up to date",
             "none": "No due dates"}[worst]
    return worst, label, vaccines


# ---------- users and access ----------
def vet_label(user):
    """'Dr Mensah, Accra Pet Clinic' style label for a vet account row."""
    if user["clinic"]:
        return f"{user['name']}, {user['clinic']}"
    return user["name"]


def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if g.user is None:
            return redirect(url_for("auth.login", next=request.path))
        return view(*a, **kw)
    return wrapped


def role_required(role):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*a, **kw):
            if g.user["role"] != role:
                abort(403)
            return view(*a, **kw)
        return wrapped
    return decorator


def pet_access(pet_id):
    """Return (pet, mode) with mode 'owner' or 'vet', or 404.

    Owners reach their own pets. A vet reaches a pet only while they have a
    confirmed or completed appointment for it, so patients stay private until
    the owner has booked and the vet has accepted.
    """
    db = get_db()
    pet = db.execute("SELECT * FROM pets WHERE id=?", (pet_id,)).fetchone()
    if pet is None:
        abort(404)
    if g.user["role"] == "owner":
        if pet["user_id"] != g.user["id"]:
            abort(404)
        return pet, "owner"
    linked = db.execute(
        "SELECT 1 FROM appointments WHERE pet_id=? AND vet_id=? "
        "AND status IN ('confirmed','completed')", (pet_id, g.user["id"])).fetchone()
    if not linked:
        abort(404)
    return pet, "vet"


def owner_pet(pet_id):
    pet, mode = pet_access(pet_id)
    if mode != "owner":
        abort(403)
    return pet


def can_modify(record):
    """Owners edit their own and legacy entries; vets only the ones they made.
    Entries recorded by a vet are locked for the owner, so records stay trustworthy."""
    if g.user["role"] == "owner":
        return record["recorded_by"] in (None, g.user["id"])
    return record["recorded_by"] == g.user["id"]
